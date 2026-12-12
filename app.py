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

LIMITE_ZONA = {1: 3, 2: 5, 3: 7, 4: 9}

ITENS_INFO = {
    "zumbi":   {"nome": "Zumbi",   "icone": "🧟", "qtd": 24, "desc": "Retira 1 vida do Caçador ao ser encontrado."},
    "amuleto": {"nome": "Amuleto", "icone": "🧿", "qtd": 2,  "desc": "Imunidade a zumbis por 5 movimentos."},
    "botas":   {"nome": "Botas",   "icone": "🥾", "qtd": 2,  "desc": "Concede 4 movimentos extras."},
    "elixir":  {"nome": "Elixir",  "icone": "🧪", "qtd": 2,  "desc": "Recupera 1 vida (máximo 5)."},
    "cruz":    {"nome": "Cruz",    "icone": "✝️", "qtd": 2,  "desc": "Bloqueia 1 ataque de zumbi."},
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
    return True, "OK"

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

@st.cache_resource
def obter_salas():
    return {}

salas = obter_salas()

def nova_sala():
    return {
        "fase": "preparacao",      # preparacao -> exploracao -> fim
        "resultado": None,         # "vitoria" | "derrota" | None
        "itens": {},               # {(r, c): tipo}
        "revelados": {},           # {(r, c): tipo}
        "vidas": 5,
        "movimentos": 0,
        "passos_extra": 0,
        "imunidade_passos": 0,
        "pos_cacador": LARGADA,
        "ultima_dir": (0, 1),
        "inventario": {"amuleto": 0, "botas": 0, "elixir": 0, "cruz": 0, "espelho": 0},
        "log": ["🕯️ Sala criada. O Necromante deve preparar o cemitério."],
        "aviso": "Necromante: selecione um elemento abaixo e toque nas casas livres para montar o cemitério."
    }

def registrar_log(estado, msg):
    estado["log"].insert(0, msg)
    estado["log"] = estado["log"][:12]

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
                registrar_log(estado, "💀 O Caçador dos Mortos caiu no cemitério.")
                return
    elif tipo in estado["inventario"]:
        if (r, c) not in estado["revelados"]:
            estado["inventario"][tipo] += 1
            estado["revelados"][(r, c)] = tipo
            registrar_log(estado, f"✨ Coletou {ITENS_INFO[tipo]['nome']} em ({r+1}, {c+1})!")

    if (r, c) == SAIDA and estado["fase"] == "exploracao":
        estado["fase"] = "fim"
        estado["resultado"] = "vitoria"
        registrar_log(estado, f"🏁 Vitória! Escapou em {estado['movimentos']} movimentos com {estado['vidas']} vidas.")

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
        estado["aviso"] = f"🗡️ Posição atual: ({nr+1}, {nc+1}) | Vidas: {estado['vidas']}."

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

with st.sidebar:
    st.header("🕯️ Sala Multiplayer")
    codigo_sala = st.text_input("Código da Sala:", value="ALMAS01").strip().upper()
    papel = st.radio(
        "Seu Papel:",
        ("necromante", "cacador"),
        format_func=lambda x: "🧙‍♂️ Necromante (Monta o Mapa)" if x == "necromante" else "🗡️ Caçador dos Mortos (Explora)"
    )
    if (
        codigo_sala not in salas
        or "log" not in salas[codigo_sala]
        or not isinstance(salas[codigo_sala].get("revelados"), dict)
    ):
        salas[codigo_sala] = nova_sala()
    estado = salas[codigo_sala]

    auto_sync = st.checkbox("🔁 Sincronizar sala (3s)", value=False)
    st.divider()
    if st.button("🔄 Resetar Sala", use_container_width=True):
        salas[codigo_sala] = nova_sala()
        st.rerun()

contagem = {k: 0 for k in ITENS_INFO}
zonas_zumbi = {1: 0, 2: 0, 3: 0, 4: 0}
for (_, c), tipo in estado["itens"].items():
    contagem[tipo] += 1
    if tipo == "zumbi":
        zonas_zumbi[obter_zona(c)] += 1

# =====================================
# FASE 1: PREPARAÇÃO (NECROMANTE)
# =====================================
if estado["fase"] == "preparacao":
    if papel == "necromante":
        st.info(estado["aviso"])
        opcoes_pincel = list(ITENS_INFO.keys()) + ["apagar"]
        pincel = st.radio(
            "Selecione o que posicionar ao tocar no tabuleiro:",
            opcoes_pincel,
            horizontal=True,
            format_func=lambda k: (
                "🧹 Remover"
                if k == "apagar"
                else f"{ITENS_INFO[k]['icone']} {ITENS_INFO[k]['nome']} ({contagem[k]}/{ITENS_INFO[k]['qtd']})"
            )
        )
        if pincel != "apagar":
            st.caption(f"ℹ️ **{ITENS_INFO[pincel]['nome']}**: {ITENS_INFO[pincel]['desc']}")

        zc1, zc2, zc3, zc4 = st.columns(4)
        zc1.metric("Zona 1 (Início)", f"{zonas_zumbi[1]}/{LIMITE_ZONA[1]} 🧟")
        zc2.metric("Zona 2 (Oeste)", f"{zonas_zumbi[2]}/{LIMITE_ZONA[2]} 🧟")
        zc3.metric("Zona 3 (Leste)", f"{zonas_zumbi[3]}/{LIMITE_ZONA[3]} 🧟")
        zc4.metric("Zona 4 (Saída)", f"{zonas_zumbi[4]}/{LIMITE_ZONA[4]} 🧟")

        col_click, col_auto, col_liberar = st.columns([2, 1, 1])
        with col_click:
            coord_input = st.text_input("Coordenada (linha,coluna):", value="", placeholder="Toque em uma casa do mapa acima...")
            if st.button("Aplicar na Casa", use_container_width=True) and "," in coord_input:
                try:
                    r, c = [int(x.strip()) for x in coord_input.split(",")[:2]]
                    if not (0 <= r < LINHAS and 0 <= c < COLUNAS):
                        estado["aviso"] = "❌ Casa fora do tabuleiro."
                    elif (r, c) in PILARES:
                        estado["aviso"] = "❌ Aqui há uma lápide indestrutível!"
                    elif pincel == "apagar":
                        if (r, c) in estado["itens"]:
                            del estado["itens"][(r, c)]
                            estado["aviso"] = f"🧹 Item removido de ({r+1}, {c+1})."
                        else:
                            estado["aviso"] = "ℹ️ Casa já vazia."
                    elif (r, c) in estado["itens"]:
                        estado["aviso"] = "❌ Já existe um elemento nessa casa!"
                    elif (r, c) in PROTEGIDAS and pincel == "zumbi":
                        estado["aviso"] = "🛡️ Área protegida ao redor da Largada ou Saída!"
                    elif contagem[pincel] >= ITENS_INFO[pincel]["qtd"]:
                        estado["aviso"] = f"⚠️ Limite atingido para {ITENS_INFO[pincel]['nome']}."
                    elif pincel == "zumbi" and zonas_zumbi[obter_zona(c)] >= LIMITE_ZONA[obter_zona(c)]:
                        z = obter_zona(c)
                        estado["aviso"] = f"⚠️ Zona {z} já atingiu {LIMITE_ZONA[z]} zumbis!"
                    else:
                        if pincel == "zumbi":
                            novos = {p for p, t in estado["itens"].items() if t == "zumbi"} | {(r, c)}
                            ok, msg = validar_duas_rotas(novos)
                            if not ok:
                                estado["aviso"] = f"🚫 Inválido: {msg}"
                            else:
                                estado["itens"][(r, c)] = "zumbi"
                                estado["aviso"] = f"✅ Zumbi em ({r+1}, {c+1}) — 2 rotas seguras mantidas."
                        else:
                            estado["itens"][(r, c)] = pincel
                            estado["aviso"] = f"✅ {ITENS_INFO[pincel]['nome']} em ({r+1}, {c+1})."
                    st.rerun()
                except ValueError:
                    estado["aviso"] = "❌ Coordenada inválida."

        with col_auto:
            st.write("")
            st.write("")
            if st.button("🎲 Preencher Auto", use_container_width=True):
                for _ in range(300):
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
                        estado["aviso"] = "🎲 Mapa gerado com 24 zumbis, 9 relíquias e 2 rotas seguras!"
                        st.rerun()

        with col_liberar:
            st.write("")
            st.write("")
            completo = all(contagem[k] == ITENS_INFO[k]["qtd"] for k in ITENS_INFO)
            if st.button("⚔️ Iniciar Partida", type="primary", disabled=not completo, use_container_width=True):
                estado["fase"] = "exploracao"
                estado["pos_cacador"] = LARGADA
                estado["vidas"] = 5
                estado["movimentos"] = 0
                estado["revelados"] = {}
                registrar_log(estado, "⚔️ Partida iniciada! O Caçador entrou pelo portão oeste.")
                st.rerun()
    else:
        st.warning("⏳ Aguardando o Necromante concluir a preparação do cemitério...")

# =====================================
# FASE 2/3: EXPLORAÇÃO E FIM
# =====================================
else:
    if estado["fase"] == "fim":
        pts = calcular_pontuacao(estado)
        if estado["resultado"] == "vitoria":
            st.success(f"🏆 Vitória do Caçador! Pontuação final: {pts} pts.")
        else:
            st.error(f"💀 Derrota do Caçador! Pontuação final: {pts} pts.")

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("❤️ Vidas", f"{estado['vidas']}/5")
    m2.metric("👣 Movimentos", estado["movimentos"])
    m3.metric("🥾 Passos Extra", estado["passos_extra"])
    m4.metric("🧿 Imunidade", estado["imunidade_passos"])
    m5.metric("🧟 Revelados", sum(1 for v in estado["revelados"].values() if v == "zumbi"))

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

payload = json.dumps({
    "cols": COLUNAS,
    "rows": LINHAS,
    "xIni": X_INI_PCT,
    "xFim": X_FIM_PCT,
    "yIni": Y_INI_PCT,
    "yFim": Y_FIM_PCT,
    "pilares": [f"{r},{c}" for r, c in PILARES],
    "protegidas": [f"{r},{c}" for r, c in PROTEGIDAS],
    "largada": f"{LARGADA[0]},{LARGADA[1]}",
    "saida": f"{SAIDA[0]},{SAIDA[1]}",
    "itens": itens_visiveis,
    "cacador": f"{estado['pos_cacador'][0]},{estado['pos_cacador'][1]}" if estado["fase"] != "preparacao" else None,
    "interativo": (papel == "necromante" and estado["fase"] == "preparacao")
})

html_board = f"""
<div style="position:relative; width:100%; max-width:1100px; margin:auto; border:2px solid #4a3b54; border-radius:10px; overflow:hidden;">
    <img src="data:image/jpeg;base64,{mapa_b64}" style="width:100%; display:block;" />
    <div id="grid-overlay" style="position:absolute; left:{X_INI_PCT*100}%; top:{Y_INI_PCT*100}%; width:{(X_FIM_PCT-X_INI_PCT)*100}%; height:{(Y_FIM_PCT-Y_INI_PCT)*100}%; display:grid; grid-template-columns:repeat({COLUNAS}, 1fr); grid-template-rows:repeat({LINHAS}, 1fr);">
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
        cell.style.border = "1px solid rgba(201,181,138,0.18)";
        cell.style.display = "flex";
        cell.style.alignItems = "center";
        cell.style.justifyContent = "center";
        cell.style.fontSize = "clamp(12px, 2vw, 24px)";
        cell.style.userSelect = "none";

        if (pilares.has(key)) {{
            cell.style.background = "rgba(180, 40, 40, 0.15)";
        }} else if (key === data.largada) {{
            cell.innerText = "🚪";
            cell.style.background = "rgba(46, 204, 113, 0.25)";
        }} else if (key === data.saida) {{
            cell.innerText = "🏁";
            cell.style.background = "rgba(241, 196, 15, 0.25)";
        }} else if (protegidas.has(key) && data.interativo) {{
            cell.style.background = "rgba(52, 152, 219, 0.15)";
        }}

        if (data.itens[key]) {{
            cell.innerText = data.itens[key];
        }}
        if (data.cacador === key) {{
            cell.innerText = "🗡️";
            cell.style.background = "rgba(231, 76, 60, 0.35)";
            cell.style.borderRadius = "6px";
        }}

        if (data.interativo && !pilares.has(key)) {{
            cell.style.cursor = "pointer";
            cell.onclick = () => {{
                const inputs = window.parent.document.querySelectorAll("input[type='text']");
                for (const inp of inputs) {{
                    if (inp.placeholder && inp.placeholder.includes("Toque em uma casa")) {{
                        const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                        nativeSetter.call(inp, key);
                        inp.dispatchEvent(new Event("input", {{ bubbles: true }}));
                        break;
                    }}
                }}
                const btns = window.parent.document.querySelectorAll("button");
                for (const b of btns) {{
                    if (b.textContent && b.textContent.includes("Aplicar na Casa")) {{
                        b.click();
                        break;
                    }}
                }}
            }};
        }}
        grid.appendChild(cell);
    }}
}}
</script>
"""

components.html(html_board, height=620)

with st.expander("📜 Registro da Noite", expanded=False):
    for linha in estado["log"]:
        st.write(linha)

if auto_sync and estado["fase"] != "fim":
    time.sleep(3)
    st.rerun()
