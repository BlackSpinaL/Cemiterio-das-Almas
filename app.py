import base64
import copy
import inspect
import json
import random
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
from PIL import Image

# =====================================
# CONFIGURAÇÕES DA PÁGINA
# =====================================
st.set_page_config(
    page_title="Cemitério das Almas",
    page_icon="💀",
    layout="wide"
)

# Requer streamlit >= 1.37 (st.fragment com run_every).
BASE_DIR = Path(__file__).resolve().parent

# Compatibilidade: versões novas usam width="stretch"; antigas, use_container_width=True.
LARGURA_TOTAL = (
    {"width": "stretch"}
    if "width" in inspect.signature(st.button).parameters
    else {"use_container_width": True}
)

COLUNAS = 19
LINHAS = 11

X_INI_PCT = 0.137
X_FIM_PCT = 0.863
Y_INI_PCT = 0.128
Y_FIM_PCT = 0.872

PILARES = frozenset(
    (r, c)
    for r in range(1, 10, 2)
    for c in range(1, 18, 2)
)

LARGADA = (5, 0)
SAIDA = (5, 18)

PROTEGIDAS = frozenset({
    (5, 0), (5, 1), (4, 0), (6, 0),
    (5, 18), (5, 17), (4, 18), (6, 18)
})

DIRECOES = ((-1, 0), (1, 0), (0, -1), (0, 1))

LIMITE_ZONA = {1: 5, 2: 7, 3: 9, 4: 11}

COR_ZONA = {
    1: "rgba(255, 224, 102, 0.24)",
    2: "rgba(255, 255, 255, 0.18)",
    3: "rgba(255, 224, 102, 0.24)",
    4: "rgba(255, 255, 255, 0.18)",
}

ITENS_INFO = {
    "zumbi":   {"nome": "Zumbi",   "icone": "🧟", "qtd": 32, "desc": "Tira 1 vida do Caçador ao ser encontrado."},
    "amuleto": {"nome": "Amuleto", "icone": "🧿", "qtd": 2,  "desc": "5 passos imunes a zumbis (revela os atravessados)."},
    "botas":   {"nome": "Botas",   "icone": "🥾", "qtd": 2,  "desc": "4 movimentos extras sem custo."},
    "elixir":  {"nome": "Elixir",  "icone": "🧪", "qtd": 2,  "desc": "Recupera 1 vida (máximo 5)."},
    "cruz":    {"nome": "Cruz",    "icone": "✝️", "qtd": 2,  "desc": "Bloqueia 1 ataque de zumbi automaticamente."},
    "espelho": {"nome": "Espelho", "icone": "🪞", "qtd": 1,  "desc": "Salta até 5 casas em linha reta (respeitando pilares)."},
}

# Parâmetros de servidor / multiplayer
SCHEMA_SALA = 3            # incrementar quando a estrutura da sala mudar
TEMPO_ASSENTO = 30         # s sem "batimento" para o assento de um papel ser considerado livre
TEMPO_SALA = 6 * 3600      # s de inatividade para a sala ser descartada
MAX_SALAS = 200            # limite de salas simultâneas em memória
HISTORICO_MAX = 200        # limite do histórico de desfazer
TEMPO_AUTO = 6.0           # s máximos para o gerador automático
INTERVALO_SYNC = 3         # s entre verificações de sincronização


def obter_zona(col):
    if col <= 4:
        return 1
    elif col <= 9:
        return 2
    elif col <= 14:
        return 3
    return 4


def normalizar_codigo(texto):
    """Mantém apenas A-Z, 0-9, _ e -, com no máximo 20 caracteres."""
    limpo = re.sub(r"[^A-Z0-9_-]", "", (texto or "").strip().upper())[:20]
    return limpo or "ALMAS01"


# =====================================
# VALIDAÇÃO DE 2 ROTAS INDEPENDENTES (FLUXO MÁXIMO)
# =====================================
@lru_cache(maxsize=4096)
def _contar_rotas(bloqueios, limite=2):
    """
    Conta (até `limite`) rotas sem casas intermediárias em comum entre
    LARGADA e SAIDA, usando fluxo máximo com divisão de nós (cada casa
    intermediária tem capacidade 1). Diferente do método guloso anterior,
    não rejeita mapas válidos por causa da escolha da 1ª rota.
    """
    def no(r, c):
        return r * COLUNAS + c

    cap = defaultdict(dict)
    for r in range(LINHAS):
        for c in range(COLUNAS):
            if (r, c) in bloqueios:
                continue
            i = no(r, c)
            cap[2 * i][2 * i + 1] = limite if (r, c) in (LARGADA, SAIDA) else 1
            cap[2 * i + 1].setdefault(2 * i, 0)
            for dr, dc in DIRECOES:
                nr, nc = r + dr, c + dc
                if 0 <= nr < LINHAS and 0 <= nc < COLUNAS and (nr, nc) not in bloqueios:
                    j = no(nr, nc)
                    cap[2 * i + 1][2 * j] = 1
                    cap[2 * j].setdefault(2 * i + 1, 0)

    origem = 2 * no(*LARGADA)
    destino = 2 * no(*SAIDA) + 1
    fluxo = 0
    while fluxo < limite:
        pai = {origem: None}
        fila = deque([origem])
        while fila and destino not in pai:
            u = fila.popleft()
            for v, capacidade in cap[u].items():
                if capacidade > 0 and v not in pai:
                    pai[v] = u
                    fila.append(v)
        if destino not in pai:
            break
        v = destino
        while pai[v] is not None:
            u = pai[v]
            cap[u][v] -= 1
            cap[v][u] += 1
            v = u
        fluxo += 1
    return fluxo


def validar_duas_rotas(zumbis_set):
    rotas = _contar_rotas(frozenset(PILARES | set(zumbis_set)))
    if rotas == 0:
        return False, "Bloqueia completamente a passagem até a saída!"
    if rotas < 2:
        return False, "Deixa menos de 2 rotas seguras independentes até a saída!"
    return True, "2 rotas seguras OK"


# =====================================
# ASSETS EM MEMÓRIA
# =====================================
@st.cache_resource(show_spinner=False)
def _mapa_b64_cache(mtime):
    img = Image.open(BASE_DIR / "cemiterio.jpg").convert("RGB")
    img.thumbnail((1800, 1800))  # reduz o peso enviado ao navegador a cada renderização
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=84, optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def carregar_mapa_b64():
    arquivo = BASE_DIR / "cemiterio.jpg"
    if not arquivo.exists():
        return None
    return _mapa_b64_cache(arquivo.stat().st_mtime)


def _remover_fundo_borda(img_rgba, tolerancia=28):
    """Remove fundo sólido conectado às bordas (ex.: fundo preto de PNG/JPG)."""
    w, h = img_rgba.size
    px = img_rgba.load()

    bordas_transparentes = 0
    total_bordas = 0
    for x in range(w):
        for y in (0, h - 1):
            total_bordas += 1
            if px[x, y][3] < 20:
                bordas_transparentes += 1
    for y in range(h):
        for x in (0, w - 1):
            total_bordas += 1
            if px[x, y][3] < 20:
                bordas_transparentes += 1
    if total_bordas > 0 and (bordas_transparentes / total_bordas) > 0.65:
        return img_rgba

    ref_r, ref_g, ref_b, _ = px[0, 0]
    if max(ref_r, ref_g, ref_b) > 70:
        return img_rgba

    visitado = [[False] * h for _ in range(w)]
    fila = deque()

    for x in range(w):
        for y in (0, h - 1):
            if not visitado[x][y]:
                visitado[x][y] = True
                fila.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if not visitado[x][y]:
                visitado[x][y] = True
                fila.append((x, y))

    while fila:
        x, y = fila.popleft()
        r, g, b, a = px[x, y]
        if abs(r - ref_r) <= tolerancia and abs(g - ref_g) <= tolerancia and abs(b - ref_b) <= tolerancia:
            px[x, y] = (r, g, b, 0)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and not visitado[nx][ny]:
                    visitado[nx][ny] = True
                    fila.append((nx, ny))

    # getbbox() só no canal alpha: funciona em qualquer versão do Pillow
    bbox = img_rgba.split()[-1].getbbox()
    if bbox:
        pad = 2
        img_rgba = img_rgba.crop((
            max(0, bbox[0] - pad),
            max(0, bbox[1] - pad),
            min(w, bbox[2] + pad),
            min(h, bbox[3] + pad),
        ))
    return img_rgba


@st.cache_resource(show_spinner=False)
def _cacador_b64_cache(nome, mtime):
    img = Image.open(BASE_DIR / nome).convert("RGBA")
    img.thumbnail((192, 192))  # reduz ANTES do flood-fill (que é O(largura*altura) em Python puro)
    img = _remover_fundo_borda(img, tolerancia=28)
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def carregar_cacador_b64():
    for nome in ("cacador.png", "cacador.jpg", "cacador.webp"):
        arquivo = BASE_DIR / nome
        if arquivo.exists():
            return _cacador_b64_cache(nome, arquivo.stat().st_mtime)
    return None


# =====================================
# SERVIDOR DE SALAS (COMPARTILHADO ENTRE SESSÕES)
# =====================================
@st.cache_resource
def obter_servidor():
    return {"salas": {}, "lock": threading.RLock()}


SERVIDOR = obter_servidor()
SALAS = SERVIDOR["salas"]
LOCK = SERVIDOR["lock"]


def nova_sala(placar=None, assentos=None, versao=0):
    agora = time.time()
    return {
        "schema": SCHEMA_SALA,
        "versao": versao,
        "criada": agora,
        "ultimo_acesso": agora,
        "assentos": assentos if assentos is not None else {},
        "fase": "preparacao",
        "resultado": None,
        "itens": {},
        "historico_edicoes": [],
        "ultima_edicao": None,
        "casa_selecionada": (5, 2),
        "revelados": {},
        "vidas": 5,
        "movimentos": 0,
        "passos_extra": 0,
        "imunidade_passos": 0,
        "pos_cacador": LARGADA,
        "ultima_dir": (0, 1),
        "inventario": {"amuleto": 0, "botas": 0, "elixir": 0, "cruz": 0, "espelho": 0},
        "placar": placar or {"necromante": 0, "cacador": 0},
        "log": ["🕯️ Sala criada. O Necromante deve preparar o cemitério."],
        "aviso": "Necromante: escolha Linha/Coluna (ou toque no mapa), confira a casa e clique em Aplicar.",
        "aviso_tipo": "info",
    }


def tocar(estado):
    """Marca a sala como alterada: os outros jogadores detectam pela versão."""
    estado["versao"] += 1
    estado["ultimo_acesso"] = time.time()


def definir_aviso(estado, msg, tipo="info"):
    estado["aviso"] = msg
    estado["aviso_tipo"] = tipo


def registrar_log(estado, msg):
    estado["log"].insert(0, msg)
    estado["log"] = estado["log"][:14]


def limpar_salas_antigas():
    agora = time.time()
    velhas = [cod for cod, est in SALAS.items() if agora - est.get("ultimo_acesso", 0) > TEMPO_SALA]
    for cod in velhas:
        del SALAS[cod]


def garantir_sala(codigo):
    """Devolve a sala REAL (chamar dentro de LOCK). None se o limite de salas foi atingido."""
    est = SALAS.get(codigo)
    if est is not None and est.get("schema") == SCHEMA_SALA:
        return est
    limpar_salas_antigas()
    if codigo not in SALAS and len(SALAS) >= MAX_SALAS:
        return None
    SALAS[codigo] = nova_sala()
    return SALAS[codigo]


# ---------- Assentos (impede dois jogadores no mesmo papel / troca de papel para espiar) ----------
def reivindicar_assento(estado, papel, token):
    agora = time.time()
    dono = estado["assentos"].get(papel)
    if dono and dono["token"] != token and (agora - dono["visto"]) < TEMPO_ASSENTO:
        return False
    estado["assentos"][papel] = {"token": token, "visto": agora}
    return True


def liberar_assento(estado, papel, token):
    dono = estado["assentos"].get(papel)
    if dono and dono["token"] == token:
        del estado["assentos"][papel]


def sou_dono(estado, papel, token):
    dono = estado["assentos"].get(papel)
    return bool(dono and dono["token"] == token)


def assento_ocupado(estado, papel):
    dono = estado["assentos"].get(papel)
    return bool(dono and (time.time() - dono["visto"]) < TEMPO_ASSENTO)


# =====================================
# REGRAS DO JOGO
# =====================================
def calcular_pontuacao(estado):
    vidas_perdidas = max(0, 5 - estado["vidas"])
    # Durante a exploração mostra a pontuação projetada (se vencesse agora)
    base = 0 if estado["resultado"] == "derrota" else 100
    return max(0, base - estado["movimentos"] - (vidas_perdidas * 10))


def calcular_contagens(estado):
    contagem = {k: 0 for k in ITENS_INFO}
    zonas_zumbi = {1: 0, 2: 0, 3: 0, 4: 0}
    for (_, c), tipo in estado["itens"].items():
        contagem[tipo] += 1
        if tipo == "zumbi":
            zonas_zumbi[obter_zona(c)] += 1
    return contagem, zonas_zumbi


def resolver_casa(estado, r, c, contar_movimento=True):
    if contar_movimento:
        estado["movimentos"] += 1

    # A imunidade vale para ESTE passo; só depois é consumida (antes, o 5º passo ficava desprotegido).
    imune = estado["imunidade_passos"] > 0
    if imune:
        estado["imunidade_passos"] -= 1

    estado["pos_cacador"] = (r, c)
    tipo = estado["itens"].get((r, c))

    if tipo == "zumbi":
        estado["revelados"][(r, c)] = "zumbi"
        if imune:
            registrar_log(estado, f"🧿 Amuleto protegeu contra o zumbi em ({r+1}, {c+1})!")
        elif estado["inventario"]["cruz"] > 0:
            estado["inventario"]["cruz"] -= 1
            registrar_log(estado, f"✝️ Cruz Sagrada baniu o zumbi em ({r+1}, {c+1})!")
        else:
            estado["vidas"] -= 1
            registrar_log(estado, f"🧟 Zumbi atacou em ({r+1}, {c+1})! Vidas restantes: {max(0, estado['vidas'])}.")
            if estado["vidas"] <= 0:
                estado["vidas"] = 0
                estado["fase"] = "fim"
                estado["resultado"] = "derrota"
                estado["placar"]["necromante"] += 1
                registrar_log(estado, "💀 O Caçador caiu. Ponto para o Necromante!")
                return
    elif tipo in estado["inventario"]:
        if (r, c) not in estado["revelados"]:
            estado["inventario"][tipo] += 1
            estado["revelados"][(r, c)] = tipo
            registrar_log(estado, f"✨ Coletou {ITENS_INFO[tipo]['nome']} em ({r+1}, {c+1})!")

    if (r, c) == SAIDA and estado["fase"] == "exploracao":
        estado["fase"] = "fim"
        estado["resultado"] = "vitoria"
        estado["placar"]["cacador"] += 1
        registrar_log(estado, f"🏁 Vitória em {estado['movimentos']} movimentos! Ponto para o Caçador.")


def mover_cacador(estado, dr, dc):
    if estado["fase"] != "exploracao":
        return
    r, c = estado["pos_cacador"]
    nr, nc = r + dr, c + dc
    if not (0 <= nr < LINHAS and 0 <= nc < COLUNAS):
        definir_aviso(estado, "🧱 Muro do cemitério: não pode sair da arena.", "warning")
        return
    if (nr, nc) in PILARES:
        definir_aviso(estado, "🪦 Lápide indestrutível bloqueia o caminho.", "warning")
        return

    estado["ultima_dir"] = (dr, dc)
    if estado["passos_extra"] > 0:
        estado["passos_extra"] -= 1
        resolver_casa(estado, nr, nc, contar_movimento=False)
        definir_aviso(estado, f"🥾 Movimento extra usado! Restam {estado['passos_extra']}.")
    else:
        resolver_casa(estado, nr, nc, contar_movimento=True)
        definir_aviso(estado, f"🏹 Posição atual: ({nr+1}, {nc+1}) | Vidas: {estado['vidas']}.")


def usar_reliquia(estado, tipo, distancia=5):
    if estado["fase"] != "exploracao" or estado["inventario"].get(tipo, 0) <= 0:
        return
    if tipo == "elixir":
        if estado["vidas"] >= 5:
            definir_aviso(estado, "❤️ Já está no máximo de 5 vidas.", "warning")
            return
        estado["inventario"]["elixir"] -= 1
        estado["vidas"] = min(5, estado["vidas"] + 1)
        registrar_log(estado, f"🧪 Elixir de Sangue usado! Vidas: {estado['vidas']}/5.")
    elif tipo == "botas":
        estado["inventario"]["botas"] -= 1
        estado["passos_extra"] += 4
        registrar_log(estado, "🥾 Botas do Ceifador ativadas (+4 movimentos sem custo).")
    elif tipo == "amuleto":
        estado["inventario"]["amuleto"] -= 1
        estado["imunidade_passos"] += 5
        registrar_log(estado, "🧿 Amuleto da Imortalidade ativado (5 passos imunes).")
    elif tipo == "cruz":
        definir_aviso(estado, "✝️ A Cruz Sagrada ativa-se automaticamente ao encontrar um zumbi.", "info")
    elif tipo == "espelho":
        dr, dc = estado["ultima_dir"]
        r, c = estado["pos_cacador"]
        alcance = max(1, min(5, int(distancia)))
        destino = (r, c)
        for passo in range(1, alcance + 1):
            nr, nc = r + dr * passo, c + dc * passo
            if not (0 <= nr < LINHAS and 0 <= nc < COLUNAS) or (nr, nc) in PILARES:
                break
            destino = (nr, nc)
        if destino == (r, c):
            definir_aviso(estado, "🪞 Sem espaço livre à frente para o Espelho.", "warning")
            return
        estado["inventario"]["espelho"] -= 1
        registrar_log(estado, f"🪞 Espelho das Almas saltou para ({destino[0]+1}, {destino[1]+1}).")
        resolver_casa(estado, destino[0], destino[1], contar_movimento=False)


def aplicar_edicao_mapa(estado, r, c, pincel):
    if not (0 <= r < LINHAS and 0 <= c < COLUNAS):
        return False, "❌ Casa fora do tabuleiro."
    if pincel != "apagar" and pincel not in ITENS_INFO:
        return False, "❌ Elemento inválido."

    zona_casa = obter_zona(c)
    contagem, zonas_zumbi = calcular_contagens(estado)

    if (r, c) in PILARES:
        return False, f"🪦 Não pode inserir aqui: L{r+1}, C{c+1} é uma lápide indestrutível."

    if pincel == "apagar":
        if (r, c) in estado["itens"]:
            anterior = estado["itens"].pop((r, c))
            estado["historico_edicoes"].append((r, c, anterior))
            estado["historico_edicoes"] = estado["historico_edicoes"][-HISTORICO_MAX:]
            estado["ultima_edicao"] = (r, c)
            return True, f"🧹 {ITENS_INFO[anterior]['nome']} removido de L{r+1}, C{c+1}."
        return False, f"ℹ️ L{r+1}, C{c+1} já está vazia."

    if (r, c) in (LARGADA, SAIDA):
        return False, f"🚪 Não pode inserir em L{r+1}, C{c+1}: portão de largada/saída."

    if (r, c) in estado["itens"]:
        atual = ITENS_INFO[estado["itens"][(r, c)]]["nome"]
        return False, f"🚫 Não pode inserir: já existe {atual} em L{r+1}, C{c+1} (Zona {zona_casa})."

    if pincel == "zumbi" and (r, c) in PROTEGIDAS:
        return False, f"🛡️ Não pode inserir zumbi em L{r+1}, C{c+1}: área protegida do portão."

    if contagem[pincel] >= ITENS_INFO[pincel]["qtd"]:
        return False, f"⚠️ Limite total atingido para {ITENS_INFO[pincel]['nome']} ({ITENS_INFO[pincel]['qtd']})."

    if pincel == "zumbi":
        if zonas_zumbi[zona_casa] >= LIMITE_ZONA[zona_casa]:
            return False, f"🚫 Limite da Zona {zona_casa} atingido ({LIMITE_ZONA[zona_casa]}/{LIMITE_ZONA[zona_casa]} zumbis)! Escolha outra área."
        novos = {p for p, t in estado["itens"].items() if t == "zumbi"} | {(r, c)}
        ok, msg = validar_duas_rotas(novos)
        if not ok:
            return False, f"🚫 Inválido em L{r+1}, C{c+1}: {msg}"

    estado["itens"][(r, c)] = pincel
    estado["historico_edicoes"].append((r, c, None))
    estado["historico_edicoes"] = estado["historico_edicoes"][-HISTORICO_MAX:]
    estado["ultima_edicao"] = (r, c)
    return True, f"✅ {ITENS_INFO[pincel]['nome']} inserido em L{r+1}, C{c+1} (Zona {zona_casa})."


def gerar_mapa_aleatorio(tempo_max=TEMPO_AUTO):
    """Gera 32 zumbis (respeitando zonas e 2 rotas) + 9 relíquias. None se estourar o tempo."""
    limite_t = time.monotonic() + tempo_max
    candidatas_por_zona = {
        z: [
            (r, c) for r in range(LINHAS) for c in range(COLUNAS)
            if obter_zona(c) == z and (r, c) not in PILARES and (r, c) not in PROTEGIDAS
        ]
        for z in LIMITE_ZONA
    }
    while time.monotonic() < limite_t:
        z_set = set()
        valido = True
        for z_id, qtd_z in LIMITE_ZONA.items():
            candidatas = candidatas_por_zona[z_id][:]
            random.shuffle(candidatas)
            escolhidas = 0
            for pos in candidatas:
                if validar_duas_rotas(z_set | {pos})[0]:
                    z_set.add(pos)
                    escolhidas += 1
                    if escolhidas == qtd_z:
                        break
            if escolhidas < qtd_z:
                valido = False
                break
        if not valido:
            continue

        itens = {pos: "zumbi" for pos in z_set}
        livres = [
            (r, c) for r in range(LINHAS) for c in range(COLUNAS)
            if (r, c) not in PILARES and (r, c) not in itens and (r, c) not in (LARGADA, SAIDA)
        ]
        random.shuffle(livres)
        idx = 0
        for tipo, info in ITENS_INFO.items():
            if tipo == "zumbi":
                continue
            for _ in range(info["qtd"]):
                itens[livres[idx]] = tipo
                idx += 1
        return itens
    return None


# =====================================
# CALLBACKS (executam ANTES do rerun, sob LOCK e com checagem de assento)
# =====================================
def _sala_para_acao(*papeis_permitidos):
    """Dentro de LOCK: devolve a sala real se o usuário ocupa um dos papéis permitidos."""
    codigo = st.session_state.get("codigo_sala")
    token = st.session_state.get("token")
    est = SALAS.get(codigo)
    if est is None:
        st.session_state["flash"] = ("error", "Sala não encontrada. Volte à tela de escolha.")
        return None
    papel = st.session_state.get("papel")
    if papel not in papeis_permitidos or not sou_dono(est, papel, token):
        st.session_state["flash"] = ("error", "Você não tem permissão para esta ação (papel/assento inválido).")
        return None
    return est


def cb_aplicar():
    with LOCK:
        est = _sala_para_acao("necromante")
        if est is None or est["fase"] != "preparacao":
            return
        r = int(st.session_state["linha_necromante"]) - 1
        c = int(st.session_state["coluna_necromante"]) - 1
        pincel = st.session_state["pincel_necromante"]
        if 0 <= r < LINHAS and 0 <= c < COLUNAS:
            est["casa_selecionada"] = (r, c)
        ok, msg = aplicar_edicao_mapa(est, r, c, pincel)
        definir_aviso(est, msg, "success" if ok else "error")
        tocar(est)


def cb_desfazer():
    with LOCK:
        est = _sala_para_acao("necromante")
        if est is None or est["fase"] != "preparacao" or not est["historico_edicoes"]:
            return
        r_prev, c_prev, anterior = est["historico_edicoes"].pop()
        if anterior is None:
            est["itens"].pop((r_prev, c_prev), None)
            msg = f"↩️ Desfeita inserção em L{r_prev+1}, C{c_prev+1}."
        else:
            est["itens"][(r_prev, c_prev)] = anterior
            msg = f"↩️ Restaurado {ITENS_INFO[anterior]['nome']} em L{r_prev+1}, C{c_prev+1}."
        est["ultima_edicao"] = (r_prev, c_prev)
        est["casa_selecionada"] = (r_prev, c_prev)
        # mantém os campos Linha/Coluna sincronizados com a casa selecionada
        st.session_state["linha_necromante"] = r_prev + 1
        st.session_state["coluna_necromante"] = c_prev + 1
        definir_aviso(est, msg, "info")
        tocar(est)


def cb_limpar():
    with LOCK:
        est = _sala_para_acao("necromante")
        if est is None or est["fase"] != "preparacao":
            return
        est["itens"] = {}
        est["historico_edicoes"] = []
        est["ultima_edicao"] = None
        definir_aviso(est, "🧹 Mapa limpo! As 4 zonas estão prontas para montagem.", "info")
        tocar(est)


def cb_auto():
    with LOCK:
        est = _sala_para_acao("necromante")
        if est is None or est["fase"] != "preparacao":
            return
        itens = gerar_mapa_aleatorio()
        if itens is None:
            definir_aviso(est, "⚠️ Não foi possível gerar o mapa a tempo. Tente de novo.", "warning")
        else:
            est["itens"] = itens
            est["historico_edicoes"] = []
            est["ultima_edicao"] = None
            definir_aviso(est, "🎲 Mapa gerado com 32 zumbis, 9 relíquias e 2 rotas seguras!", "success")
        tocar(est)


def cb_iniciar():
    with LOCK:
        est = _sala_para_acao("necromante")
        if est is None or est["fase"] != "preparacao":
            return
        # Revalida no servidor (a tela do usuário pode estar desatualizada)
        contagem, _ = calcular_contagens(est)
        zumbis = {p for p, t in est["itens"].items() if t == "zumbi"}
        completo = all(contagem[k] == ITENS_INFO[k]["qtd"] for k in ITENS_INFO)
        rotas_ok, _ = validar_duas_rotas(zumbis)
        if not completo or not rotas_ok or (zumbis & PROTEGIDAS) or (zumbis & PILARES):
            definir_aviso(est, "⚠️ O mapa não está completo/válido para iniciar.", "error")
            tocar(est)
            return
        est["fase"] = "exploracao"
        est["resultado"] = None
        est["pos_cacador"] = LARGADA
        est["ultima_dir"] = (0, 1)
        est["vidas"] = 5
        est["movimentos"] = 0
        est["passos_extra"] = 0
        est["imunidade_passos"] = 0
        est["inventario"] = {"amuleto": 0, "botas": 0, "elixir": 0, "cruz": 0, "espelho": 0}
        est["revelados"] = {}
        definir_aviso(est, "🏹 Boa caçada! Use as setas para explorar o cemitério.", "info")
        registrar_log(est, "⚔️ Partida iniciada! O Caçador entrou pelo portão oeste.")
        tocar(est)


def cb_mover(dr, dc):
    with LOCK:
        est = _sala_para_acao("cacador")
        if est is None:
            return
        mover_cacador(est, dr, dc)
        tocar(est)


def cb_reliquia(tipo):
    with LOCK:
        est = _sala_para_acao("cacador")
        if est is None:
            return
        usar_reliquia(est, tipo, st.session_state.get("distancia_espelho", 5))
        tocar(est)


def _reiniciar_sala(est, codigo):
    SALAS[codigo] = nova_sala(
        placar=dict(est["placar"]),
        assentos=est["assentos"],
        versao=est["versao"] + 1,
    )


def cb_resetar():
    with LOCK:
        est = _sala_para_acao("necromante")  # só o Necromante pode reiniciar a sala
        if est is None:
            return
        _reiniciar_sala(est, st.session_state["codigo_sala"])


def cb_revanche():
    with LOCK:
        est = _sala_para_acao("necromante", "cacador")
        if est is None or est["fase"] != "fim":
            return
        _reiniciar_sala(est, st.session_state["codigo_sala"])


def cb_voltar():
    with LOCK:
        est = SALAS.get(st.session_state.get("codigo_sala"))
        if est is not None:
            liberar_assento(est, st.session_state.get("papel"), st.session_state.get("token"))
    st.session_state["entrou_na_sala"] = False


def cb_trocar_sala_papel():
    novo_codigo = normalizar_codigo(st.session_state.get("sidebar_sala"))
    novo_papel = st.session_state.get("sidebar_papel")
    antigo_codigo = st.session_state["codigo_sala"]
    antigo_papel = st.session_state["papel"]
    token = st.session_state["token"]

    def reverter(msg):
        st.session_state["sidebar_sala"] = antigo_codigo
        st.session_state["sidebar_papel"] = antigo_papel
        st.session_state["flash"] = ("warning", msg)

    if novo_papel not in ("necromante", "cacador"):
        reverter("Papel inválido.")
        return
    if novo_codigo == antigo_codigo and novo_papel == antigo_papel:
        st.session_state["sidebar_sala"] = novo_codigo
        return

    with LOCK:
        est_novo = garantir_sala(novo_codigo)
        if est_novo is None:
            reverter("Limite de salas atingido. Tente mais tarde.")
            return
        if not reivindicar_assento(est_novo, novo_papel, token):
            reverter(f"O papel '{novo_papel}' já está ocupado na sala {novo_codigo}.")
            return
        est_antigo = SALAS.get(antigo_codigo)
        if est_antigo is not None and (antigo_codigo, antigo_papel) != (novo_codigo, novo_papel):
            liberar_assento(est_antigo, antigo_papel, token)
        tocar(est_novo)

    st.session_state["codigo_sala"] = novo_codigo
    st.session_state["papel"] = novo_papel
    st.session_state["sidebar_sala"] = novo_codigo
    st.query_params["sala"] = novo_codigo
    st.query_params["papel"] = novo_papel


# =====================================
# SINCRONIZAÇÃO (fragmento leve: sem time.sleep, sem travar a tela)
# =====================================
@st.fragment(run_every=INTERVALO_SYNC)
def vigiar_sala(codigo, papel, token, versao_vista):
    with LOCK:
        est = SALAS.get(codigo)
        if est is None:
            versao, meu_assento = -1, False
        else:
            dono = est["assentos"].get(papel)
            meu_assento = bool(dono and dono["token"] == token)
            if meu_assento:
                dono["visto"] = time.time()  # batimento: mantém o assento reservado
            versao = est["versao"]
    mudou = versao != versao_vista and not st.session_state.get("pausar_sync", False)
    if mudou or not meu_assento:
        st.rerun()


# =====================================
# ESTILO GÓTICO
# =====================================
st.markdown("""
<style>
.stApp { background: linear-gradient(180deg, #07080d, #141021); color: #e5d9c5; }
h1 { color: #c9b58a; font-family: Georgia, serif; text-align: center; margin-bottom: 0; }
.subtitle { color: #8b799e; text-align: center; font-style: italic; margin-bottom: 12px; }
</style>
""", unsafe_allow_html=True)

st.title("💀 Cemitério das Almas")
st.markdown("<p class='subtitle'>A última noite dos vivos • Multiplayer por Sala</p>", unsafe_allow_html=True)

mapa_b64 = carregar_mapa_b64()
if not mapa_b64:
    st.error("⚠️ Arquivo 'cemiterio.jpg' não encontrado na mesma pasta do app.py.")
    st.stop()

cacador_b64 = carregar_cacador_b64()

flash = st.session_state.pop("flash", None)
if flash:
    {"error": st.error, "warning": st.warning}.get(flash[0], st.info)(flash[1])

# =====================================
# TELA INICIAL (LOBBY DE ESCOLHA)
# =====================================
params = st.query_params
sala_query = normalizar_codigo(params.get("sala", "ALMAS01"))
papel_query = params.get("papel", "")

st.session_state.setdefault("token", uuid.uuid4().hex)
st.session_state.setdefault("entrou_na_sala", False)
st.session_state.setdefault("codigo_sala", sala_query)
st.session_state.setdefault("papel", papel_query if papel_query in ("necromante", "cacador") else "necromante")
st.session_state.setdefault("pausar_sync", False)
token = st.session_state["token"]

if not st.session_state["entrou_na_sala"]:
    st.markdown("### Escolha sua sala e seu papel antes de entrar")
    with st.container(border=True):
        sala_lobby = normalizar_codigo(st.text_input("Código da Sala:", value=st.session_state["codigo_sala"], max_chars=20))
        papel_lobby = st.radio(
            "Seu Papel:",
            ("necromante", "cacador"),
            index=0 if st.session_state["papel"] == "necromante" else 1,
            format_func=lambda x: "🧙‍♂️ Necromante (Monta o Mapa e acompanha o Caçador)" if x == "necromante" else "🏹 Caçador dos Mortos (Explora o cemitério)"
        )
        with LOCK:
            prev = SALAS.get(sala_lobby)  # só consulta: digitar um código não cria sala
            if prev is not None and prev.get("schema") == SCHEMA_SALA:
                resumo = (
                    f"Estado atual da sala **{sala_lobby}**: fase **{prev['fase']}** • "
                    f"placar Necro {prev['placar']['necromante']} x {prev['placar']['cacador']} Caçador • "
                    f"Necromante {'🔴 ocupado' if assento_ocupado(prev, 'necromante') else '🟢 livre'} • "
                    f"Caçador {'🔴 ocupado' if assento_ocupado(prev, 'cacador') else '🟢 livre'}."
                )
            else:
                resumo = f"A sala **{sala_lobby}** ainda não existe e será criada ao entrar."
        st.caption(resumo)
        if st.button("🚪 Entrar na Sala", type="primary", key="btn_entrar", **LARGURA_TOTAL):
            erro = None
            with LOCK:
                est_entrada = garantir_sala(sala_lobby)
                if est_entrada is None:
                    erro = "Limite de salas atingido. Tente novamente mais tarde."
                elif not reivindicar_assento(est_entrada, papel_lobby, token):
                    erro = f"O papel '{papel_lobby}' já está ocupado nesta sala. Escolha o outro papel ou aguarde alguns segundos."
                else:
                    tocar(est_entrada)
            if erro:
                st.error(erro)
            else:
                st.session_state["codigo_sala"] = sala_lobby
                st.session_state["papel"] = papel_lobby
                st.session_state["entrou_na_sala"] = True
                st.session_state["sidebar_sala"] = sala_lobby
                st.session_state["sidebar_papel"] = papel_lobby
                st.query_params["sala"] = sala_lobby
                st.query_params["papel"] = papel_lobby
                st.rerun()
    st.stop()

codigo_sala = st.session_state["codigo_sala"]
papel = st.session_state["papel"]

# Snapshot imutável da sala: a renderização nunca itera sobre dados que outra sessão esteja alterando.
perdeu_assento = False
with LOCK:
    sala_real = garantir_sala(codigo_sala)
    if sala_real is None:
        estado = None
    elif not reivindicar_assento(sala_real, papel, token):
        estado = None
        perdeu_assento = True
    else:
        sala_real["ultimo_acesso"] = time.time()
        estado = copy.deepcopy(sala_real)

if estado is None:
    st.session_state["entrou_na_sala"] = False
    st.session_state["flash"] = (
        "error",
        "Seu assento nesta sala foi ocupado por outra pessoa. Escolha novamente."
        if perdeu_assento else "Limite de salas atingido. Tente mais tarde."
    )
    st.rerun()

# =====================================
# BARRA LATERAL (MENU + INSTRUÇÕES)
# =====================================
with st.sidebar:
    st.header("🕯️ Sala Multiplayer")
    st.session_state.setdefault("sidebar_sala", codigo_sala)
    st.session_state.setdefault("sidebar_papel", papel)
    st.text_input("Código da Sala:", key="sidebar_sala", max_chars=20, on_change=cb_trocar_sala_papel)
    st.radio(
        "Seu Papel:",
        ("necromante", "cacador"),
        key="sidebar_papel",
        on_change=cb_trocar_sala_papel,
        format_func=lambda x: "🧙‍♂️ Necromante (Monta o Mapa)" if x == "necromante" else "🏹 Caçador dos Mortos (Explora)"
    )

    st.button("🚪 Voltar para Tela de Escolha", key="btn_voltar", on_click=cb_voltar, **LARGURA_TOTAL)

    p1, p2 = st.columns(2)
    p1.metric("🧙‍♂️ Necro", estado["placar"]["necromante"])
    p2.metric("🏹 Caçador", estado["placar"]["cacador"])

    st.toggle("⏸️ Pausar sync automático", key="pausar_sync")
    mostrar_zonas = st.checkbox("🟨⬜ Mostrar zonas (alto contraste)", value=True, key="chk_zonas")

    if not cacador_b64:
        st.caption("ℹ️ `cacador.png` não encontrado na pasta do app; usando ícone 🏹.")

    c_rst, c_rev = st.columns(2)
    with c_rst:
        st.button(
            "🔄 Resetar", key="btn_resetar", on_click=cb_resetar,
            disabled=(papel != "necromante"), help="Somente o Necromante pode reiniciar a sala.",
            **LARGURA_TOTAL
        )
    with c_rev:
        st.button(
            "♻️ Revanche", key="btn_revanche", on_click=cb_revanche,
            disabled=(estado["fase"] != "fim"), help="Disponível ao fim da partida.",
            **LARGURA_TOTAL
        )

    st.divider()
    st.subheader("📜 Instruções do Jogo")
    st.markdown("""
**Objetivo:** o Caçador sai do portão oeste (`L6, C1`) e tenta chegar ao portão leste (`L6, C19`) com **5 vidas**.

**Preparação (Necromante):**
* **32 Zumbis** divididos nas 4 zonas: **Z1** (5), **Z2** (7), **Z3** (9), **Z4** (11).
* **9 Relíquias:** 2 Amuletos, 2 Botas, 2 Elixires, 2 Cruzes, 1 Espelho.
* Portões e casas vizinhas ficam protegidos contra zumbis.
* Nada pode ser colocado sobre os portões de largada e saída.
* Sempre devem existir **2 rotas seguras** até a saída.

**Exploração (Caçador):**
* Zumbi revela-se e tira **1 vida** (salvo proteção).
* **🧿 Amuleto:** 5 passos imunes a zumbis.
* **🥾 Botas:** +4 movimentos sem custo.
* **🧪 Elixir:** +1 vida (até 5).
* **✝️ Cruz:** bloqueia 1 zumbi automaticamente.
* **🪞 Espelho:** salto de até 5 casas em linha reta (você escolhe a distância).

**Pontuação:** `max(0, 100 - movimentos - 10 * vidas_perdidas)`.
""")

contagem, zonas_zumbi = calcular_contagens(estado)
zumbis_atuais = {pos for pos, t in estado["itens"].items() if t == "zumbi"}
rotas_ok, status_rotas = validar_duas_rotas(zumbis_atuais)


def exibir_aviso(est):
    {"success": st.success, "error": st.error, "warning": st.warning}.get(est.get("aviso_tipo"), st.info)(est["aviso"])


# =====================================
# FASE 1: PREPARAÇÃO (NECROMANTE)
# =====================================
if estado["fase"] == "preparacao":
    if papel == "necromante":
        exibir_aviso(estado)
        opcoes_pincel = list(ITENS_INFO.keys()) + ["apagar"]
        pincel = st.radio(
            "Elemento selecionado:",
            opcoes_pincel,
            key="pincel_necromante",
            horizontal=True,
            format_func=lambda k: (
                "🧹 Remover"
                if k == "apagar"
                else f"{ITENS_INFO[k]['icone']} {ITENS_INFO[k]['nome']} ({contagem[k]}/{ITENS_INFO[k]['qtd']})"
            )
        )
        if pincel != "apagar":
            st.caption(f"ℹ️ **{ITENS_INFO[pincel]['nome']}**: {ITENS_INFO[pincel]['desc']}")

        zc1, zc2, zc3, zc4, zc5 = st.columns(5)
        zc1.metric("🟨 Z1 (C1–5)", f"{zonas_zumbi[1]}/{LIMITE_ZONA[1]} 🧟")
        zc2.metric("⬜ Z2 (C6–10)", f"{zonas_zumbi[2]}/{LIMITE_ZONA[2]} 🧟")
        zc3.metric("🟨 Z3 (C11–15)", f"{zonas_zumbi[3]}/{LIMITE_ZONA[3]} 🧟")
        zc4.metric("⬜ Z4 (C16–19)", f"{zonas_zumbi[4]}/{LIMITE_ZONA[4]} 🧟")
        zc5.metric("🛣️ Rotas", "✅ 2+" if rotas_ok else "⚠️ <2")

        r_padrao, c_padrao = estado["casa_selecionada"]
        st.session_state.setdefault("linha_necromante", r_padrao + 1)
        st.session_state.setdefault("coluna_necromante", c_padrao + 1)
        l1, l2, l3 = st.columns([1, 1, 1.4])
        with l1:
            st.number_input("Linha", min_value=1, max_value=LINHAS, step=1, key="linha_necromante")
        with l2:
            st.number_input("Coluna", min_value=1, max_value=COLUNAS, step=1, key="coluna_necromante")
        with l3:
            st.write("")
            st.button("📌 Aplicar", key="btn_aplicar", on_click=cb_aplicar, **LARGURA_TOTAL)

        b1, b2, b3, b4 = st.columns(4)
        with b1:
            st.button("↩️ Desfazer", key="btn_desfazer", on_click=cb_desfazer,
                      disabled=not estado["historico_edicoes"], **LARGURA_TOTAL)
        with b2:
            st.button("🧹 Limpar", key="btn_limpar", on_click=cb_limpar, **LARGURA_TOTAL)
        with b3:
            st.button("🎲 Auto", key="btn_auto", on_click=cb_auto, **LARGURA_TOTAL)
        with b4:
            completo = all(contagem[k] == ITENS_INFO[k]["qtd"] for k in ITENS_INFO) and rotas_ok
            st.button("⚔️ Iniciar", key="btn_iniciar", type="primary", on_click=cb_iniciar,
                      disabled=not completo, **LARGURA_TOTAL)
    else:
        with st.container(border=True):
            st.info("⏳ **Aguardando o Necromante montar a sala...** Assim que ele clicar em Iniciar, o jogo libera aqui.")
            st.button("🔄 Verificar agora", key="btn_verificar", **LARGURA_TOTAL)

# =====================================
# FASE 2/3: EXPLORAÇÃO E FIM
# =====================================
else:
    pts = calcular_pontuacao(estado)
    pos_r, pos_c = estado["pos_cacador"]

    if estado["fase"] == "fim":
        if estado["resultado"] == "vitoria":
            st.success(f"🏆 Vitória do Caçador! Pontuação final: {pts} pts.")
        else:
            st.error(f"💀 Derrota do Caçador! Pontuação final: {pts} pts.")
        st.caption("Use **♻️ Revanche** na barra lateral para jogar de novo (o placar é mantido).")
    elif papel == "necromante":
        st.info(f"👁️ Acompanhando o Caçador em **L{pos_r+1}, C{pos_c+1}** • Pontuação projetada: **{pts} pts**.")

    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("❤️ Vidas", f"{estado['vidas']}/5")
    m2.metric("👣 Movimentos", estado["movimentos"])
    m3.metric("📍 Posição", f"L{pos_r+1},C{pos_c+1}")
    m4.metric("🥾 Extras", estado["passos_extra"])
    m5.metric("🧿 Imunidade", estado["imunidade_passos"])
    m6.metric("⭐ Pontos", pts)

    if papel == "cacador" and estado["fase"] == "exploracao":
        c_dir, c_inv = st.columns([1.1, 1.9])
        with c_dir:
            st.subheader("Direção")
            _, up, _ = st.columns(3)
            with up:
                st.button("⬆️", key="mv_cima", on_click=cb_mover, args=(-1, 0), **LARGURA_TOTAL)
            left, down, right = st.columns(3)
            with left:
                st.button("⬅️", key="mv_esq", on_click=cb_mover, args=(0, -1), **LARGURA_TOTAL)
            with down:
                st.button("⬇️", key="mv_baixo", on_click=cb_mover, args=(1, 0), **LARGURA_TOTAL)
            with right:
                st.button("➡️", key="mv_dir", on_click=cb_mover, args=(0, 1), **LARGURA_TOTAL)

        with c_inv:
            st.subheader("Inventário de Relíquias")
            inv = estado["inventario"]
            ic1, ic2, ic3, ic4, ic5 = st.columns(5)
            ic1.button(f"🧿 ({inv['amuleto']})", key="rel_amuleto", disabled=inv["amuleto"] <= 0,
                       on_click=cb_reliquia, args=("amuleto",), **LARGURA_TOTAL)
            ic2.button(f"🥾 ({inv['botas']})", key="rel_botas", disabled=inv["botas"] <= 0,
                       on_click=cb_reliquia, args=("botas",), **LARGURA_TOTAL)
            ic3.button(f"🧪 ({inv['elixir']})", key="rel_elixir", disabled=inv["elixir"] <= 0,
                       on_click=cb_reliquia, args=("elixir",), **LARGURA_TOTAL)
            ic4.button(f"✝️ ({inv['cruz']})", key="rel_cruz", disabled=True, **LARGURA_TOTAL)
            ic5.button(f"🪞 ({inv['espelho']})", key="rel_espelho", disabled=inv["espelho"] <= 0,
                       on_click=cb_reliquia, args=("espelho",), **LARGURA_TOTAL)
            if inv["espelho"] > 0:
                st.selectbox("🪞 Distância do salto (casas)", [1, 2, 3, 4, 5], index=4, key="distancia_espelho")
            st.caption(estado["aviso"])

# =====================================
# RENDERIZAÇÃO DO TABULEIRO
# =====================================
itens_visiveis = {}
if papel == "necromante" or estado["fase"] == "fim":
    for (r, c), tipo in estado["itens"].items():
        itens_visiveis[f"{r},{c}"] = ITENS_INFO[tipo]["icone"]
else:
    for (r, c), tipo in estado["revelados"].items():
        itens_visiveis[f"{r},{c}"] = ITENS_INFO[tipo]["icone"]

modo_coords = (papel == "necromante" and estado["fase"] == "preparacao")
mostrar_overlay_zonas = (mostrar_zonas and modo_coords)
zonas_grid = {f"{r},{c}": COR_ZONA[obter_zona(c)] for r in range(LINHAS) for c in range(COLUNAS)} if mostrar_overlay_zonas else {}
ultima_key = f"{estado['ultima_edicao'][0]},{estado['ultima_edicao'][1]}" if estado.get("ultima_edicao") else None
selecionada_key = f"{estado['casa_selecionada'][0]},{estado['casa_selecionada'][1]}" if modo_coords else None

payload = json.dumps({
    "cols": COLUNAS,
    "rows": LINHAS,
    "pilares": [f"{r},{c}" for r, c in PILARES],
    "protegidas": [f"{r},{c}" for r, c in PROTEGIDAS],
    "largada": f"{LARGADA[0]},{LARGADA[1]}",
    "saida": f"{SAIDA[0]},{SAIDA[1]}",
    "itens": itens_visiveis,
    "zonas": zonas_grid,
    "ultima": ultima_key,
    "selecionada": selecionada_key,
    "cacador": f"{estado['pos_cacador'][0]},{estado['pos_cacador'][1]}" if estado["fase"] != "preparacao" else None,
    "cacadorSprite": cacador_b64,
    "interativo": modo_coords
})

cabecalho_zonas = ""
if mostrar_overlay_zonas:
    cabecalho_zonas = f"""
    <div style="display:grid; grid-template-columns:5fr 5fr 5fr 4fr; gap:4px; margin-bottom:6px; font-family:monospace; font-size:clamp(9px, 1.2vw, 12px); font-weight:bold;">
        <div style="background:rgba(255,224,102,0.22); color:#ffe066; border:1px solid #ffe066; border-radius:6px; padding:3px 4px; text-align:center; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">
            🟨 Z1 (C1–5) • {LIMITE_ZONA[1]}
        </div>
        <div style="background:rgba(255,255,255,0.14); color:#ffffff; border:1px solid #ffffff; border-radius:6px; padding:3px 4px; text-align:center; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">
            ⬜ Z2 (C6–10) • {LIMITE_ZONA[2]}
        </div>
        <div style="background:rgba(255,224,102,0.22); color:#ffe066; border:1px solid #ffe066; border-radius:6px; padding:3px 4px; text-align:center; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">
            🟨 Z3 (C11–15) • {LIMITE_ZONA[3]}
        </div>
        <div style="background:rgba(255,255,255,0.14); color:#ffffff; border:1px solid #ffffff; border-radius:6px; padding:3px 4px; text-align:center; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">
            ⬜ Z4 (C16–19) • {LIMITE_ZONA[4]}
        </div>
    </div>
    """

regua_topo_html = ""
regua_esq_html = ""
offset_esq_css = "0px"
if modo_coords:
    offset_esq_css = "24px"
    cols_labels = "".join(
        f"<div style='display:flex;align-items:center;justify-content:center;color:#ffe066;font-family:monospace;font-size:clamp(8px,1vw,11px);font-weight:bold;'>{c}</div>"
        for c in range(1, COLUNAS + 1)
    )
    rows_labels = "".join(
        f"<div style='display:flex;align-items:center;justify-content:center;color:#ffe066;font-family:monospace;font-size:clamp(8px,1vw,11px);font-weight:bold;'>{r}</div>"
        for r in range(1, LINHAS + 1)
    )
    regua_topo_html = f"""
    <div style="display:grid; grid-template-columns:{offset_esq_css} 1fr; margin-bottom:2px;">
        <div></div>
        <div style="position:relative; height:18px;">
            <div style="position:absolute; left:{X_INI_PCT*100}%; width:{(X_FIM_PCT-X_INI_PCT)*100}%; height:100%; display:grid; grid-template-columns:repeat({COLUNAS}, 1fr);">
                {cols_labels}
            </div>
        </div>
    </div>
    """
    regua_esq_html = f"""
    <div style="position:relative; width:{offset_esq_css}; flex-shrink:0;">
        <div style="position:absolute; top:{Y_INI_PCT*100}%; height:{(Y_FIM_PCT-Y_INI_PCT)*100}%; width:100%; display:grid; grid-template-rows:repeat({LINHAS}, 1fr);">
            {rows_labels}
        </div>
    </div>
    """

html_board = f"""
<style>body {{ margin: 0; }}</style>
<div id="raiz" style="width:100%; max-width:1100px; margin:auto;">
    {cabecalho_zonas}
    {regua_topo_html}
    <div style="display:flex; align-items:stretch;">
        {regua_esq_html}
        <div style="position:relative; flex:1; border:2px solid #4a3b54; border-radius:10px; overflow:hidden;">
            <img id="mapa-img" src="data:image/jpeg;base64,{mapa_b64}" style="width:100%; display:block;" />
            <div id="grid-overlay" style="position:absolute; left:{X_INI_PCT*100}%; top:{Y_INI_PCT*100}%; width:{(X_FIM_PCT-X_INI_PCT)*100}%; height:{(Y_FIM_PCT-Y_INI_PCT)*100}%; display:grid; grid-template-columns:repeat({COLUNAS}, 1fr); grid-template-rows:repeat({LINHAS}, 1fr);">
            </div>
        </div>
    </div>
</div>
<script>
const data = {payload};
const grid = document.getElementById("grid-overlay");
const pilares = new Set(data.pilares);
const protegidas = new Set(data.protegidas);

function setarCampo(rotulo, indice, valor) {{
    try {{
        const doc = window.parent.document;
        let el = doc.querySelector('input[aria-label="' + rotulo + '"]');
        if (!el) {{ el = doc.querySelectorAll("input[type='number']")[indice]; }}
        if (!el) return;
        const setter = Object.getOwnPropertyDescriptor(window.parent.HTMLInputElement.prototype, "value").set;
        el.focus();
        setter.call(el, String(valor));
        el.dispatchEvent(new Event("input", {{ bubbles: true }}));
        el.dispatchEvent(new Event("change", {{ bubbles: true }}));
        el.blur();  // o blur faz o Streamlit confirmar o valor no servidor
    }} catch (e) {{
        console.warn("Não foi possível preencher o campo " + rotulo + ":", e);
    }}
}}

for (let r = 0; r < data.rows; r++) {{
    for (let c = 0; c < data.cols; c++) {{
        const key = r + "," + c;
        const cell = document.createElement("div");
        cell.style.border = "1px solid rgba(255,255,255,0.22)";
        cell.style.display = "flex";
        cell.style.alignItems = "center";
        cell.style.justifyContent = "center";
        cell.style.fontSize = "clamp(12px, 2vw, 24px)";
        cell.style.userSelect = "none";

        if (data.zonas[key]) {{
            cell.style.background = data.zonas[key];
            if (c === 4 || c === 9 || c === 14) {{
                cell.style.borderRight = "2px dashed #ffe066";
            }}
        }}
        if (pilares.has(key)) {{
            cell.style.background = "rgba(30, 30, 35, 0.45)";
        }} else if (key === data.largada) {{
            cell.innerText = "🚪";
            cell.style.background = "rgba(255, 224, 102, 0.35)";
        }} else if (key === data.saida) {{
            cell.innerText = "🏁";
            cell.style.background = "rgba(255, 255, 255, 0.35)";
        }} else if (protegidas.has(key) && data.interativo) {{
            cell.style.outline = "1px dotted #ffffff";
            cell.style.outlineOffset = "-2px";
        }}

        if (data.itens[key]) {{
            cell.innerText = data.itens[key];
            cell.style.background = "rgba(10, 10, 14, 0.72)";
            cell.style.borderRadius = "4px";
        }}
        if (data.selecionada === key && data.interativo) {{
            cell.style.outline = "2px solid #ffffff";
            cell.style.outlineOffset = "-2px";
        }}
        if (data.ultima === key && data.interativo) {{
            cell.style.boxShadow = "inset 0 0 0 2px #ffe066";
        }}
        if (data.cacador === key) {{
            cell.style.background = "rgba(255, 224, 102, 0.35)";
            cell.style.border = "2px solid #ffe066";
            cell.style.boxShadow = "0 0 10px #ffe066";
            cell.style.borderRadius = "6px";
            cell.style.zIndex = "3";
            if (data.cacadorSprite) {{
                const img = document.createElement("img");
                img.src = "data:image/png;base64," + data.cacadorSprite;
                img.style.width = "98%";
                img.style.height = "98%";
                img.style.objectFit = "contain";
                img.style.filter = "drop-shadow(0 0 3px rgba(0,0,0,0.85))";
                cell.innerText = "";
                cell.appendChild(img);
            }} else {{
                cell.innerText = "🏹";
            }}
        }}

        if (data.interativo && !pilares.has(key)) {{
            const zonaNum = c <= 4 ? 1 : (c <= 9 ? 2 : (c <= 14 ? 3 : 4));
            cell.style.cursor = "pointer";
            cell.title = `L${{r+1}}, C${{c+1}} • Zona ${{zonaNum}}`;
            cell.onclick = () => {{
                setarCampo("Linha", 0, r + 1);
                setarCampo("Coluna", 1, c + 1);
                cell.style.outline = "2px solid #ffe066";
                cell.style.outlineOffset = "-2px";
            }};
        }}
        grid.appendChild(cell);
    }}
}}

function ajustarAltura() {{
    try {{
        const raiz = document.getElementById("raiz");
        if (window.frameElement && raiz) {{
            window.frameElement.style.height = Math.ceil(raiz.getBoundingClientRect().height + 8) + "px";
        }}
    }} catch (e) {{ /* sem acesso ao iframe pai: mantém a altura fixa */ }}
}}
document.getElementById("mapa-img").addEventListener("load", ajustarAltura);
window.addEventListener("load", ajustarAltura);
window.addEventListener("resize", ajustarAltura);
ajustarAltura();
</script>
"""

components.html(html_board, height=690 if modo_coords else 665)

with st.expander("📜 Registro da Noite", expanded=False):
    for linha in estado["log"]:
        st.write(linha)

# Verifica mudanças feitas pelo outro jogador (e mantém o assento reservado) sem bloquear a tela.
vigiar_sala(codigo_sala, papel, token, estado["versao"])
