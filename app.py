import streamlit as st
import streamlit.components.v1 as components
from PIL import Image
from pathlib import Path
from collections import deque
import base64, json, random, time
from io import BytesIO

# =====================================
# CONFIGURAÇÕES DA PÁGINA
# =====================================
st.set_page_config(
    page_title="Cemitério das Almas",
    page_icon="💀",
    layout="wide"
)

COLUNAS = 19
LINHAS = 11

X_INI_PCT = 0.137
X_FIM_PCT = 0.863
Y_INI_PCT = 0.128
Y_FIM_PCT = 0.872

PILARES = {
    (r, c)
    for r in range(1, 10, 2)
    for c in range(1, 18, 2)
}

LARGADA = (5, 0)
SAIDA = (5, 18)

PROTEGIDAS = {
    (5, 0), (5, 1), (4, 0), (6, 0),
    (5, 18), (5, 17), (4, 18), (6, 18)
}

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

def obter_zona(col):
    if col <= 4:
        return 1
    elif col <= 9:
        return 2
    elif col <= 14:
        return 3
    return 4

# =====================================
# VALIDAÇÃO DE 2 ROTAS INDEPENDENTES (BFS)
# =====================================
def encontrar_caminho_bfs(bloqueios):
    fila = deque([[LARGADA]])
    visitados = {LARGADA}
    while fila:
        caminho = fila.popleft()
        r, c = caminho[-1]
        if (r, c) == SAIDA:
            return caminho
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if 0 <= nr < LINHAS and 0 <= nc < COLUNAS:
                if (nr, nc) not in bloqueios and (nr, nc) not in visitados:
                    visitados.add((nr, nc))
                    fila.append(caminho + [(nr, nc)])
    return None

def validar_duas_rotas(zumbis_set):
    rota_1 = encontrar_caminho_bfs(PILARES | zumbis_set)
    if not rota_1:
        return False, "Bloqueia completamente a passagem até a saída!"
    intermediarias = set(rota_1[1:-1])
    rota_2 = encontrar_caminho_bfs(PILARES | zumbis_set | intermediarias)
    if not rota_2:
        return False, "Deixa menos de 2 rotas seguras independentes até a saída!"
    return True, "2 rotas seguras OK"

# =====================================
# ASSETS E SALAS EM MEMÓRIA
# =====================================
@st.cache_resource
def carregar_mapa_b64():
    arquivo = Path("cemiterio.jpg")
    if not arquivo.exists():
        return None
    img = Image.open(arquivo).convert("RGB")
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode()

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

    bbox = img_rgba.getbbox()
    if bbox:
        pad = 2
        img_rgba = img_rgba.crop((
            max(0, bbox[0] - pad),
            max(0, bbox[1] - pad),
            min(w, bbox[2] + pad),
            min(h, bbox[3] + pad),
        ))
    return img_rgba

@st.cache_resource
def carregar_cacador_b64():
    for nome in ("cacador.png", "cacador.jpg", "cacador.webp"):
        arquivo = Path(nome)
        if arquivo.exists():
            img = Image.open(arquivo).convert("RGBA")
            img = _remover_fundo_borda(img, tolerancia=28)
            buf = BytesIO()
            img.save(buf, format="PNG")
            return base64.b64encode(buf.getvalue()).decode()
    return None

@st.cache_resource
def obter_salas():
    return {}

salas = obter_salas()

def nova_sala(placar=None):
    return {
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
        "aviso": "Necromante: escolha Linha/Coluna (ou toque no mapa), confira a casa e clique em Aplicar."
    }

def registrar_log(estado, msg):
    estado["log"].insert(0, msg)
    estado["log"] = estado["log"][:14]

def calcular_pontuacao(estado):
    vidas_perdidas = max(0, 5 - estado["vidas"])
    base = 100 if estado["resultado"] == "vitoria" else 0
    return max(0, base - estado["movimentos"] - (vidas_perdidas * 10))

def resolver_casa(estado, r, c, contar_movimento=True):
    if contar_movimento:
        estado["movimentos"] += 1
    if estado["imunidade_passos"] > 0:
        estado["imunidade_passos"] -= 1

    estado["pos_cacador"] = (r, c)
    tipo = estado["itens"].get((r, c))

    if tipo == "zumbi":
        estado["revelados"][(r, c)] = "zumbi"
        if estado["imunidade_passos"] > 0:
            registrar_log(estado, f"🧿 Amuleto protegeu contra o zumbi em ({r+1}, {c+1})!")
        elif estado["inventario"]["cruz"] > 0:
            estado["inventario"]["cruz"] -= 1
            registrar_log(estado, f"✝️ Cruz Sagrada baniu o zumbi em ({r+1}, {c+1})!")
        else:
            estado["vidas"] -= 1
            registrar_log(estado, f"🧟 Zumbi atacou em ({r+1}, {c+1})! Vidas restantes: {estado['vidas']}.")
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
        estado["aviso"] = "🧱 Muro do cemitério: não pode sair da arena."
        return
    if (nr, nc) in PILARES:
        estado["aviso"] = "🪦 Lápide indestrutível bloqueia o caminho."
        return

    estado["ultima_dir"] = (dr, dc)
    if estado["passos_extra"] > 0:
        estado["passos_extra"] -= 1
        resolver_casa(estado, nr, nc, contar_movimento=False)
        estado["aviso"] = f"🥾 Movimento extra usado! Restam {estado['passos_extra']}."
    else:
        resolver_casa(estado, nr, nc, contar_movimento=True)
        estado["aviso"] = f"🏹 Posição atual: ({nr+1}, {nc+1}) | Vidas: {estado['vidas']}."

def usar_reliquia(estado, tipo):
    if estado["fase"] != "exploracao" or estado["inventario"].get(tipo, 0) <= 0:
        return
    if tipo == "elixir":
        if estado["vidas"] >= 5:
            estado["aviso"] = "❤️ Já está no máximo de 5 vidas."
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
        estado["aviso"] = "✝️ A Cruz Sagrada ativa-se automaticamente ao encontrar um zumbi."
    elif tipo == "espelho":
        dr, dc = estado["ultima_dir"]
        r, c = estado["pos_cacador"]
        destino = (r, c)
        for passo in range(1, 6):
            nr, nc = r + dr * passo, c + dc * passo
            if not (0 <= nr < LINHAS and 0 <= nc < COLUNAS) or (nr, nc) in PILARES:
                break
            destino = (nr, nc)
        if destino == (r, c):
            estado["aviso"] = "🪞 Sem espaço livre à frente para o Espelho."
            return
        estado["inventario"]["espelho"] -= 1
        registrar_log(estado, f"🪞 Espelho das Almas saltou para ({destino[0]+1}, {destino[1]+1}).")
        resolver_casa(estado, destino[0], destino[1], contar_movimento=False)

def aplicar_edicao_mapa(estado, r, c, pincel, contagem, zonas_zumbi):
    zona_casa = obter_zona(c)
    if not (0 <= r < LINHAS and 0 <= c < COLUNAS):
        return False, "❌ Casa fora do tabuleiro."
    if (r, c) in PILARES:
        return False, f"🪦 Não pode inserir aqui: L{r+1}, C{c+1} é uma lápide indestrutível."

    if pincel == "apagar":
        if (r, c) in estado["itens"]:
            anterior = estado["itens"].pop((r, c))
            estado["historico_edicoes"].append((r, c, anterior))
            estado["ultima_edicao"] = (r, c)
            return True, f"🧹 {ITENS_INFO[anterior]['nome']} removido de L{r+1}, C{c+1}."
        return False, f"ℹ️ L{r+1}, C{c+1} já está vazia."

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
    estado["ultima_edicao"] = (r, c)
    return True, f"✅ {ITENS_INFO[pincel]['nome']} inserido em L{r+1}, C{c+1} (Zona {zona_casa})."

def garantir_sala(codigo):
    if (
        codigo not in salas
        or "log" not in salas[codigo]
        or not isinstance(salas[codigo].get("revelados"), dict)
        or "historico_edicoes" not in salas[codigo]
        or "placar" not in salas[codigo]
        or "casa_selecionada" not in salas[codigo]
    ):
        salas[codigo] = nova_sala()
    return salas[codigo]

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
    st.error("⚠️ Arquivo 'cemiterio.jpg' não encontrado na raiz do repositório.")
    st.stop()

cacador_b64 = carregar_cacador_b64()

# =====================================
# TELA INICIAL (LOBBY DE ESCOLHA)
# =====================================
params = st.query_params
sala_query = params.get("sala", "ALMAS01").strip().upper() or "ALMAS01"
papel_query = params.get("papel", "")

if "entrou_na_sala" not in st.session_state:
    st.session_state["entrou_na_sala"] = False
if "codigo_sala" not in st.session_state:
    st.session_state["codigo_sala"] = sala_query
if "papel" not in st.session_state:
    st.session_state["papel"] = papel_query if papel_query in ("necromante", "cacador") else "necromante"
if "pausar_sync" not in st.session_state:
    st.session_state["pausar_sync"] = False

if not st.session_state["entrou_na_sala"]:
    st.markdown("### Escolha sua sala e seu papel antes de entrar")
    with st.container(border=True):
        sala_lobby = st.text_input("Código da Sala:", value=st.session_state["codigo_sala"]).strip().upper() or "ALMAS01"
        papel_lobby = st.radio(
            "Seu Papel:",
            ("necromante", "cacador"),
            index=0 if st.session_state["papel"] == "necromante" else 1,
            format_func=lambda x: "🧙‍♂️ Necromante (Monta o Mapa e acompanha o Caçador)" if x == "necromante" else "🏹 Caçador dos Mortos (Explora o cemitério)"
        )
        estado_prev = garantir_sala(sala_lobby)
        st.caption(
            f"Estado atual da sala **{sala_lobby}**: fase **{estado_prev['fase']}** • "
            f"placar Necro {estado_prev['placar']['necromante']} x {estado_prev['placar']['cacador']} Caçador."
        )
        if st.button("🚪 Entrar na Sala", type="primary", use_container_width=True):
            st.session_state["codigo_sala"] = sala_lobby
            st.session_state["papel"] = papel_lobby
            st.session_state["entrou_na_sala"] = True
            st.query_params["sala"] = sala_lobby
            st.query_params["papel"] = papel_lobby
            st.rerun()
    st.stop()

codigo_sala = st.session_state["codigo_sala"]
papel = st.session_state["papel"]
estado = garantir_sala(codigo_sala)

# =====================================
# BARRA LATERAL (MENU + INSTRUÇÕES)
# =====================================
with st.sidebar:
    st.header("🕯️ Sala Multiplayer")
    novo_codigo = st.text_input("Código da Sala:", value=codigo_sala, key="sidebar_sala").strip().upper() or "ALMAS01"
    novo_papel = st.radio(
        "Seu Papel:",
        ("necromante", "cacador"),
        index=0 if papel == "necromante" else 1,
        key="sidebar_papel",
        format_func=lambda x: "🧙‍♂️ Necromante (Monta o Mapa)" if x == "necromante" else "🏹 Caçador dos Mortos (Explora)"
    )
    if novo_codigo != codigo_sala or novo_papel != papel:
        st.session_state["codigo_sala"] = novo_codigo
        st.session_state["papel"] = novo_papel
        st.query_params["sala"] = novo_codigo
        st.query_params["papel"] = novo_papel
        st.rerun()

    if st.button("🚪 Voltar para Tela de Escolha", use_container_width=True):
        st.session_state["entrou_na_sala"] = False
        st.rerun()

    p1, p2 = st.columns(2)
    p1.metric("🧙‍♂️ Necro", estado["placar"]["necromante"])
    p2.metric("🏹 Caçador", estado["placar"]["cacador"])

    st.toggle("⏸️ Pausar sync automático", key="pausar_sync")
    mostrar_zonas = st.checkbox("🟨⬜ Mostrar zonas (alto contraste)", value=True)

    if not cacador_b64:
        st.caption("ℹ️ `cacador.png` não encontrado na raiz; usando ícone 🏹.")

    c_rst, c_rev = st.columns(2)
    with c_rst:
        if st.button("🔄 Resetar", use_container_width=True):
            salas[codigo_sala] = nova_sala(placar=estado["placar"].copy())
            st.rerun()
    with c_rev:
        if st.button("♻️ Revanche", use_container_width=True):
            salas[codigo_sala] = nova_sala(placar=estado["placar"].copy())
            st.rerun()

    st.divider()
    st.subheader("📜 Instruções do Jogo")
    st.markdown("""
**Objetivo:** o Caçador sai do portão oeste (`L6, C1`) e tenta chegar ao portão leste (`L6, C19`) com **5 vidas**.

**Preparação (Necromante):**
* **32 Zumbis** divididos nas 4 zonas: **Z1** (5), **Z2** (7), **Z3** (9), **Z4** (11).
* **9 Relíquias:** 2 Amuletos, 2 Botas, 2 Elixires, 2 Cruzes, 1 Espelho.
* Portões e casas vizinhas ficam protegidos contra zumbis.
* Sempre devem existir **2 rotas seguras** até a saída.

**Exploração (Caçador):**
* Zumbi revela-se e tira **1 vida** (salvo proteção).
* **🧿 Amuleto:** 5 passos imunes a zumbis.
* **🥾 Botas:** +4 movimentos sem custo.
* **🧪 Elixir:** +1 vida (até 5).
* **✝️ Cruz:** bloqueia 1 zumbi automaticamente.
* **🪞 Espelho:** salto de até 5 casas em linha reta.

**Pontuação:** `max(0, 100 - movimentos - 10 * vidas_perdidas)`.
""")

contagem = {k: 0 for k in ITENS_INFO}
zonas_zumbi = {1: 0, 2: 0, 3: 0, 4: 0}
for (_, c), tipo in estado["itens"].items():
    contagem[tipo] += 1
    if tipo == "zumbi":
        zonas_zumbi[obter_zona(c)] += 1

zumbis_atuais = {pos for pos, t in estado["itens"].items() if t == "zumbi"}
rotas_ok, status_rotas = validar_duas_rotas(zumbis_atuais)

# =====================================
# FASE 1: PREPARAÇÃO (NECROMANTE)
# =====================================
if estado["fase"] == "preparacao":
    if papel == "necromante":
        st.info(estado["aviso"])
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
        l1, l2, l3 = st.columns([1, 1, 1.4])
        with l1:
            linha_sel = st.number_input("Linha", min_value=1, max_value=LINHAS, value=r_padrao + 1, step=1, key="linha_necromante")
        with l2:
            col_sel = st.number_input("Coluna", min_value=1, max_value=COLUNAS, value=c_padrao + 1, step=1, key="coluna_necromante")
        with l3:
            st.write("")
            if st.button("📌 Aplicar", use_container_width=True):
                r_idx, c_idx = int(linha_sel) - 1, int(col_sel) - 1
                estado["casa_selecionada"] = (r_idx, c_idx)
                ok, msg = aplicar_edicao_mapa(estado, r_idx, c_idx, pincel, contagem, zonas_zumbi)
                estado["aviso"] = msg
                (st.success if ok else st.error)(msg)
                st.toast(msg)
                st.rerun()

        b1, b2, b3, b4 = st.columns(4)
        with b1:
            if st.button("↩️ Desfazer", disabled=not estado["historico_edicoes"], use_container_width=True):
                r_prev, c_prev, anterior = estado["historico_edicoes"].pop()
                if anterior is None:
                    estado["itens"].pop((r_prev, c_prev), None)
                    msg = f"↩️ Desfeita inserção em L{r_prev+1}, C{c_prev+1}."
                else:
                    estado["itens"][(r_prev, c_prev)] = anterior
                    msg = f"↩️ Restaurado {ITENS_INFO[anterior]['nome']} em L{r_prev+1}, C{c_prev+1}."
                estado["ultima_edicao"] = (r_prev, c_prev)
                estado["casa_selecionada"] = (r_prev, c_prev)
                estado["aviso"] = msg
                st.toast(msg)
                st.rerun()
        with b2:
            if st.button("🧹 Limpar", use_container_width=True):
                estado["itens"] = {}
                estado["historico_edicoes"] = []
                estado["ultima_edicao"] = None
                estado["aviso"] = "🧹 Mapa limpo! As 4 zonas estão prontas para montagem."
                st.toast(estado["aviso"])
                st.rerun()
        with b3:
            if st.button("🎲 Auto", use_container_width=True):
                gerado = False
                for _ in range(800):
                    z_set = set()
                    valido = True
                    for z_id, qtd_z in LIMITE_ZONA.items():
                        candidatas = [
                            (r, c) for r in range(LINHAS) for c in range(COLUNAS)
                            if obter_zona(c) == z_id and (r, c) not in PILARES and (r, c) not in PROTEGIDAS
                        ]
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
                    if valido:
                        temp = {pos: "zumbi" for pos in z_set}
                        livres = [
                            (r, c) for r in range(LINHAS) for c in range(COLUNAS)
                            if (r, c) not in PILARES and (r, c) not in temp and (r, c) not in {LARGADA, SAIDA}
                        ]
                        random.shuffle(livres)
                        idx = 0
                        for tipo, info in ITENS_INFO.items():
                            if tipo == "zumbi":
                                continue
                            for _ in range(info["qtd"]):
                                temp[livres[idx]] = tipo
                                idx += 1
                        estado["itens"] = temp
                        estado["historico_edicoes"] = []
                        estado["aviso"] = "🎲 Mapa gerado com 32 zumbis, 9 relíquias e 2 rotas seguras!"
                        gerado = True
                        st.toast(estado["aviso"])
                        st.rerun()
                if not gerado:
                    estado["aviso"] = "⚠️ Não foi possível gerar 32 zumbis com 2 rotas seguras em 800 tentativas. Tente de novo."
                    st.toast(estado["aviso"])
        with b4:
            completo = all(contagem[k] == ITENS_INFO[k]["qtd"] for k in ITENS_INFO) and rotas_ok
            if st.button("⚔️ Iniciar", type="primary", disabled=not completo, use_container_width=True):
                estado["fase"] = "exploracao"
                estado["pos_cacador"] = LARGADA
                estado["vidas"] = 5
                estado["movimentos"] = 0
                estado["passos_extra"] = 0
                estado["imunidade_passos"] = 0
                estado["inventario"] = {"amuleto": 0, "botas": 0, "elixir": 0, "cruz": 0, "espelho": 0}
                estado["revelados"] = {}
                registrar_log(estado, "⚔️ Partida iniciada! O Caçador entrou pelo portão oeste.")
                st.rerun()
    else:
        with st.container(border=True):
            st.info("⏳ **Aguardando o Necromante montar a sala...** Assim que ele clicar em Iniciar, o jogo libera aqui.")
            if st.button("🔄 Verificar agora", use_container_width=True):
                st.rerun()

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
    elif papel == "necromante":
        st.info(f"👁️ Acompanhando o Caçador em **L{pos_r+1}, C{pos_c+1}** • Pontuação parcial: **{pts} pts**.")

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
                if st.button("⬆️", use_container_width=True):
                    mover_cacador(estado, -1, 0)
                    st.rerun()
            left, down, right = st.columns(3)
            with left:
                if st.button("⬅️", use_container_width=True):
                    mover_cacador(estado, 0, -1)
                    st.rerun()
            with down:
                if st.button("⬇️", use_container_width=True):
                    mover_cacador(estado, 1, 0)
                    st.rerun()
            with right:
                if st.button("➡️", use_container_width=True):
                    mover_cacador(estado, 0, 1)
                    st.rerun()

        with c_inv:
            st.subheader("Inventário de Relíquias")
            inv = estado["inventario"]
            ic1, ic2, ic3, ic4, ic5 = st.columns(5)
            if ic1.button(f"🧿 ({inv['amuleto']})", disabled=inv["amuleto"] <= 0, use_container_width=True):
                usar_reliquia(estado, "amuleto")
                st.rerun()
            if ic2.button(f"🥾 ({inv['botas']})", disabled=inv["botas"] <= 0, use_container_width=True):
                usar_reliquia(estado, "botas")
                st.rerun()
            if ic3.button(f"🧪 ({inv['elixir']})", disabled=inv["elixir"] <= 0, use_container_width=True):
                usar_reliquia(estado, "elixir")
                st.rerun()
            ic4.button(f"✝️ ({inv['cruz']})", disabled=True, use_container_width=True)
            if ic5.button(f"🪞 ({inv['espelho']})", disabled=inv["espelho"] <= 0, use_container_width=True):
                usar_reliquia(estado, "espelho")
                st.rerun()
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
<div style="width:100%; max-width:1100px; margin:auto;">
    {cabecalho_zonas}
    {regua_topo_html}
    <div style="display:flex; align-items:stretch;">
        {regua_esq_html}
        <div style="position:relative; flex:1; border:2px solid #4a3b54; border-radius:10px; overflow:hidden;">
            <img src="data:image/jpeg;base64,{mapa_b64}" style="width:100%; display:block;" />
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
                const inputs = window.parent.document.querySelectorAll("input[type='number']");
                if (inputs.length >= 2) {{
                    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                    setter.call(inputs[0], String(r + 1));
                    inputs[0].dispatchEvent(new Event("input", {{ bubbles: true }}));
                    setter.call(inputs[0], String(r + 1));
                    inputs[0].dispatchEvent(new Event("change", {{ bubbles: true }}));
                    setter.call(inputs[1], String(c + 1));
                    inputs[1].dispatchEvent(new Event("input", {{ bubbles: true }}));
                    inputs[1].dispatchEvent(new Event("change", {{ bubbles: true }}));
                }}
                cell.style.outline = "2px solid #ffe066";
                cell.style.outlineOffset = "-2px";
            }};
        }}
        grid.appendChild(cell);
    }}
}}
</script>
"""

components.html(html_board, height=690 if modo_coords else 665)

with st.expander("📜 Registro da Noite", expanded=False):
    for linha in estado["log"]:
        st.write(linha)

aguardando_inicio = (papel == "cacador" and estado["fase"] == "preparacao")
acompanhando_partida = (papel == "necromante" and estado["fase"] == "exploracao")
if (aguardando_inicio or acompanhando_partida) and not st.session_state["pausar_sync"] and estado["fase"] != "fim":
    time.sleep(3)
    st.rerun()
