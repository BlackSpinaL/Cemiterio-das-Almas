import streamlit as st
from PIL import Image, ImageDraw
from pathlib import Path

# Configuração da página
st.set_page_config(
    page_title="Cemitério das Almas",
    page_icon="💀",
    layout="wide"
)

# Constantes do tabuleiro 19x11
COLUNAS = 19
LINHAS = 11

# Pilares nas coordenadas (linha ímpar, coluna ímpar)
PILARES = {
    (linha, coluna)
    for linha in range(1, 10, 2)
    for coluna in range(1, 18, 2)
}

# Estilo visual
st.markdown("""
<style>
.stApp {
    background: linear-gradient(180deg, #07080d, #141021);
    color: #e5d9c5;
}
h1 {
    color: #c9b58a;
    font-family: 'Georgia', serif;
    text-shadow: 0 0 10px rgba(201, 181, 138, 0.4);
    text-align: center;
    margin-bottom: 0px;
}
.subtitle {
    color: #8b799e;
    text-align: center;
    font-style: italic;
    font-size: 1rem;
    margin-bottom: 15px;
}
.stMetric {
    background-color: #120e1c;
    padding: 10px;
    border-radius: 8px;
    border: 1px solid #4a3b54;
    text-align: center;
}
</style>
""", unsafe_allow_html=True)

st.title("💀 Cemitério das Almas")
st.markdown("<p class='subtitle'>A última noite dos vivos • Tabuleiro Tático Gótico</p>", unsafe_allow_html=True)

arquivo_mapa = Path("cemiterio.jpg")

if not arquivo_mapa.exists():
    st.warning("⚠️ O arquivo 'cemiterio.jpg' não foi encontrado na raiz do seu repositório.")
    st.info("👉 Baixe a imagem gerada acima, nomeie como 'cemiterio.jpg' e envie para o GitHub na mesma pasta do app.py!")
    st.stop()

try:
    imagem_original = Image.open(arquivo_mapa).convert("RGBA")
    W, H = imagem_original.size

    # Coordenadas calibradas da área da arena
    X_INICIO = round(W * 0.125)
    X_FIM = round(W * 0.875)
    Y_INICIO = round(H * 0.115)
    Y_FIM = round(H * 0.885)

    # Camada da grade
    camada_grade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    desenho = ImageDraw.Draw(camada_grade)

    largura_casa = (X_FIM - X_INICIO) / COLUNAS
    altura_casa = (Y_FIM - Y_INICIO) / LINHAS

    # Linhas da grade
    for c in range(COLUNAS + 1):
        x = round(X_INICIO + c * largura_casa)
        desenho.line([(x, Y_INICIO), (x, Y_FIM)], fill=(201, 181, 138, 100), width=1)

    for r in range(LINHAS + 1):
        y = round(Y_INICIO + r * altura_casa)
        desenho.line([(X_INICIO, y), (X_FIM, y)], fill=(201, 181, 138, 100), width=1)

    # Destaque das lápides/pilares
    for r, c in PILARES:
        x1 = round(X_INICIO + c * largura_casa)
        y1 = round(Y_INICIO + r * altura_casa)
        x2 = round(X_INICIO + (c + 1) * largura_casa)
        y2 = round(Y_INICIO + (r + 1) * altura_casa)
        desenho.rectangle([x1 + 2, y1 + 2, x2 - 2, y2 - 2], outline=(190, 50, 50, 150), width=2)

    tabuleiro_final = Image.alpha_composite(imagem_original, camada_grade)
    st.image(tabuleiro_final, use_container_width=True)

except Exception as e:
    st.error(f"Erro ao processar imagem: {e}")

st.divider()
c1, c2, c3, c4 = st.columns(4)
with c1:
    st.metric(label="Casas Livres", value=f"{COLUNAS * LINHAS - len(PILARES)}")
with c2:
    st.metric(label="Lápides (Pilares)", value=f"{len(PILARES)}")
with c3:
    st.metric(label="Zumbis Ocultos", value="24")
with c4:
    st.metric(label="Relíquias", value="9")

st.success("🔮 Tabuleiro calibrado! Pronto para começar a posicionar os mortos.")
