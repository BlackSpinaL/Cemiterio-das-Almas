import streamlit as st
import streamlit.components.v1 as components
from PIL import Image
from pathlib import Path
from collections import deque
import base64, json, random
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

# Proporções exatas calibradas da arena
X_INI_PCT = 0.137
X_FIM_PCT = 0.863
Y_INI_PCT = 0.128
Y_FIM_PCT = 0.872

# 45 Pilares indestrutíveis (linha ímpar, coluna ímpar)
PILARES = {
    (r, c)
    for r in range(1, 10, 2)
    for c in range(1, 18, 2)
}

# Portões (Largada à esquerda, Saída à direita)
LARGADA = (5, 0)
SAIDA = (5, 18)

# Casas protegidas ao redor da Largada e da Saída (sem zumbis)
PROTEGIDAS = {
    (5, 0), (5, 1), (4, 0), (6, 0),
    (5, 18), (5, 17), (4, 18), (6, 18)
}

# Limites de Zumbis por Zona (Total = 24)
LIMITE_ZONA = {1: 3, 2: 5, 3: 7, 4: 9}

# Catálogo de itens do Necromante
ITENS_INFO = {
    "zumbi":    {"nome": "Zumbi",    "icone": "🧟", "qtd": 24, "desc": "Retira 1 vida do Caçador ao ser encontrado."},
    "amuleto":  {"nome": "Amuleto",  "icone": "🧿", "qtd": 2,  "desc": "Imunidade a zumbis por 5 movimentos."},
    "botas":    {"nome": "Botas",    "icone": "🥾", "qtd": 2,  "desc": "Concede 4 movimentos extras."},
    "elixir":   {"nome": "Elixir",   "icone": "🧪", "qtd": 2,  "desc": "Recupera 1 vida (máximo 5)."},
    "cruz":     {"nome": "Cruz",     "icone": "✝️", "qtd": 2,  "desc": "Bloqueia 1 ataque de zumbi."},
    "espelho":  {"nome": "Espelho",  "icone": "🪞", "qtd": 1,  "desc": "Teletransporta 5 casas à frente."},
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
    # 1ª rota sem pilares e sem zumbis
    bloqueios_1 = PILARES | zumbis_set
    rota_1 = encontrar_caminho_bfs(bloqueios_1)
    if not rota_1:
        return False, "Bloqueia completamente a passagem até a saída!"

    # 2ª rota independente (não reutiliza casas intermediárias da rota 1)
    intermediarias = set(rota_1[1:-1])
    bloqueios_2 = PILARES | zumbis_set | intermediarias
    rota_2 = encontrar_caminho_bfs(bloqueios_2)
    if not rota_2:
        return False, "Deixa menos de 2 rotas seguras independentes até a saída!"

    return True, "OK"

# =====================================
# ESTADO COMPARTILHADO DAS SALAS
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
        "fase": "preparacao",   # preparacao -> exploracao -> fim
        "itens": {},            # {(r, c): tipo}
        "vidas": 5,
        "movimentos": 0,
        "pos_cacador": LARGADA,
        "revelados": [],
        "aviso": "Necromante: selecione um elemento abaixo e toque nas casas livres para montar o cemitério."
    }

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
st.markdown("<p class='subtitle'>A última noite dos vivos • Preparação do Tabuleiro</p>", unsafe_allow_html=True)

mapa_b64 = carregar_mapa_b64()
if not mapa_b64:
    st.error("⚠️ Arquivo 'cemiterio.jpg' não encontrado na raiz do repositório.")
    st.stop()

# Sidebar: Sala e Papel
with st.sidebar:
    st.header("🕯️ Sala Multiplayer")
    codigo_sala = st.text_input("Código da Sala:", value="ALMAS01").strip().upper()
    papel = st.radio(
        "Seu Papel:",
        ("necromante", "cacador"),
        format_func=lambda x: "🧙‍♂️ Necromante (Monta o Mapa)" if x == "necromante" else "🗡️ Caçador dos Mortos (Explora)"
    )
    if codigo_sala not in salas:
        salas[codigo_sala] = nova_sala()
    estado = salas[codigo_sala]

    st.divider()
    if st.button("🔄 Resetar Sala", use_container_width=True):
        salas[codigo_sala] = nova_sala()
        st.rerun()

# =====================================
# CONTAGEM ATUAL DOS ITENS POSICIONADOS
# =====================================
contagem = {k: 0 for k in ITENS_INFO}
zonas_zumbi = {1: 0, 2: 0, 3: 0, 4: 0}
for (r, c), tipo in estado["itens"].items():
    contagem[tipo] += 1
    if tipo == "zumbi":
        zonas_zumbi[obter_zona(c)] += 1

# =====================================
# CONTROLES DO NECROMANTE
# =====================================
if papel == "necromante" and estado["fase"] == "preparacao":
    st.info(estado["aviso"])

    # Seletor do item/ação atual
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

    # Status das 4 Zonas
    zc1, zc2, zc3, zc4 = st.columns(4)
    zc1.metric("Zona 1 (Início)", f"{zonas_zumbi[1]}/{LIMITE_ZONA[1]} 🧟")
    zc2.metric("Zona 2 (Oeste)", f"{zonas_zumbi[2]}/{LIMITE_ZONA[2]} 🧟")
    zc3.metric("Zona 3 (Leste)", f"{zonas_zumbi[3]}/{LIMITE_ZONA[3]} 🧟")
    zc4.metric("Zona 4 (Saída)", f"{zonas_zumbi[4]}/{LIMITE_ZONA[4]} 🧟")

    # Input oculto para receber o clique vindo do JavaScript
    col_click, col_auto, col_liberar = st.columns([2, 1, 1])
    with col_click:
        coord_input = st.text_input("Coordenada clicada (linha,coluna):", value="", placeholder="Toque em uma casa do mapa acima...")
        if st.button("Aplicar na Casa", use_container_width=True) and "," in coord_input:
            try:
                r_str, c_str = coord_input.split(",")
                r, c = int(r_str.strip()), int(c_str.strip())
                if not (0 <= r < LINHAS and 0 <= c < COLUNAS):
                    estado["aviso"] = "❌ Casa fora do tabuleiro."
                elif (r, c) in PILARES:
                    estado["aviso"] = "❌ Aqui há uma lápide indestrutível!"
                elif pincel == "apagar":
                    if (r, c) in estado["itens"]:
                        del estado["itens"][(r, c)]
                        estado["aviso"] = f"🧹 Item removido da casa ({r+1}, {c+1})."
                    else:
                        estado["aviso"] = "ℹ️ Essa casa já está vazia."
                elif (r, c) in estado["itens"]:
                    estado["aviso"] = "❌ Já existe um elemento nessa casa! Use 'Remover' antes."
                elif (r, c) in PROTEGIDAS and pincel == "zumbi":
                    estado["aviso"] = "🛡️ Área protegida ao redor da Largada ou Saída! Não pode colocar zumbi aqui."
                elif contagem[pincel] >= ITENS_INFO[pincel]["qtd"]:
                    estado["aviso"] = f"⚠️ Limite atingido para {ITENS_INFO[pincel]['nome']} ({ITENS_INFO[pincel]['qtd']})."
                elif pincel == "zumbi" and zonas_zumbi[obter_zona(c)] >= LIMITE_ZONA[obter_zona(c)]:
                    z = obter_zona(c)
                    estado["aviso"] = f"⚠️ A Zona {z} já atingiu o máximo de {LIMITE_ZONA[z]} zumbis!"
                else:
                    if pincel == "zumbi":
                        novos_zumbis = {pos for pos, t in estado["itens"].items() if t == "zumbi"} | {(r, c)}
                        ok, msg = validar_duas_rotas(novos_zumbis)
                        if not ok:
                            estado["aviso"] = f"🚫 Posição inválida: {msg}"
                        else:
                            estado["itens"][(r, c)] = "zumbi"
                            estado["aviso"] = f"✅ Zumbi posicionado em ({r+1}, {c+1}) — 2 rotas seguras mantidas!"
                    else:
                        estado["itens"][(r, c)] = pincel
                        estado["aviso"] = f"✅ {ITENS_INFO[pincel]['nome']} escondido em ({r+1}, {c+1})!"
                st.rerun()
            except ValueError:
                estado["aviso"] = "❌ Coordenada inválida."

    with col_auto:
        st.write("")
        st.write("")
        if st.button("🎲 Preencher Auto (Teste)", use_container_width=True):
            for _ in range(300):
                temp = {}
                z_set = set()
                valido = True
                for z_id, qtd_z in LIMITE_ZONA.items():
                    candidatas = [
                        (r, c) for r in range(LINHAS) for c in range(COLUNAS)
                        if obter_zona(c) == z_id and (r, c) not in PILARES and (r, c) not in PROTEGIDAS
                    ]
                    random.shuffle(candidatas)
                    escolhidas = []
                    for pos in candidatas:
                        ok, _ = validar_duas_rotas(z_set | {pos})
                        if ok:
                            z_set.add(pos)
                            escolhidas.append(pos)
                            if len(escolhidas) == qtd_z:
                                break
                    if len(escolhidas) < qtd_z:
                        valido = False
                        break
                if valido:
                    for pos in z_set:
                        temp[pos] = "zumbi"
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
                    estado["aviso"] = "🎲 Mapa gerado automaticamente com 24 zumbis, 9 relíquias e 2 rotas seguras!"
                    st.rerun()

    with col_liberar:
        st.write("")
        st.write("")
        completo = all(contagem[k] == ITENS_INFO[k]["qtd"] for k in ITENS_INFO)
        if st.button("⚔️ Iniciar Partida", type="primary", disabled=not completo, use_container_width=True):
            estado["fase"] = "exploracao"
            estado["aviso"] = "⚔️ O Caçador dos Mortos entrou no cemitério!"
            st.rerun()

# =====================================
# RENDERIZAÇÃO DO TABULEIRO INTERATIVO
# =====================================
itens_visiveis = {}
if papel == "necromante" or estado["fase"] == "fim":
    for (r, c), tipo in estado["itens"].items():
        itens_visiveis[f"{r},{c}"] = ITENS_INFO[tipo]["icone"]

payload = json.dumps({
    "bg": mapa_b64,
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
    "interativo": (papel == "necromante" and estado["fase"] == "preparacao")
})

html_board = f"""
<div style="position:relative; width:100%; max-width:1100px; margin:auto; border:2px solid #4a3b54; border-radius:10px; overflow:hidden;">
    <img id="bg-img" src="data:image/jpeg;base64,{mapa_b64}" style="width:100%; display:block;" />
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

        if (data.interativo && !pilares.has(key)) {{
            cell.style.cursor = "pointer";
            cell.onmouseenter = () => cell.style.background = "rgba(201,181,138,0.28)";
            cell.onmouseleave = () => cell.style.background = protegidas.has(key) ? "rgba(52,152,219,0.15)" : "transparent";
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
