import streamlit as st
from PIL import Image, ImageDraw
from pathlib import Path

# =====================================
# CONFIGURAÇÕES DA PÁGINA
# =====================================
st.set_page_config(
    page_title="Cemitério das Almas",
    page_icon="💀",
    layout="wide"
)

# =====================================
# CONFIGURAÇÕES EXATAS DO TABULEIRO (19x11)
# =====================================
COLUNAS = 19
LINHAS = 11

# Coordenadas internas exatas da arena do novo mapa
X_INICIO = 211
X_FIM = 1711  # Largura da arena: 1500px (19 colunas ~ 78.9px cada)
Y_INICIO = 125
Y_FIM = 993   # Altura da arena: 868px (11 linhas ~ 78.9px cada)

# Pilares matemáticos em linhas/colunas ímpares (0-indexed: 1, 3, 5, 7, 9 / 1, 3..17)
PILARES = {
    (linha, coluna)
    for linha in range(1, 10, 2)
    for coluna in range(1, 18, 2)
}

# =====================================
# ESTILO VISUAL GÓTICO
# =====================================
st.markdown("""
<style>
.stApp {
    background: linear-gradient(180deg, #06070c, #130f1f);
    color: #e5d9c5;
}
h1 {
    color: #c9b58a;
    font-family: 'Georgia', serif;
    text-shadow: 0 0 10px rgba(201, 181, 138, 0.3);
    text-align: center;
    margin-bottom: 0px;
}
.subtitle {
    color: #8b799e;
    text-align: center;
    font-style: italic;
    font-size: 1.1rem;
    margin-bottom: 20px;
}
.stMetric {
    background-color: #120e1c;
    padding: 15px;
    border-radius: 8px;
    border: 1px solid #4a3b54;
    text-align: center;
}
</style>
""", unsafe_allow_html=True)

st.title("💀 Cemitério das Almas")
st.markdown("<p class='subtitle'>A última noite dos vivos • Tabuleiro Tático Gótico</p>", unsafe_allow_html=True)

# =====================================
# CARREGAR E DESENHAR GRADE
# =====================================
arquivo_mapa = Path("cemiterio.jpg")

if not arquivo_mapa.exists():
    st.error("⚠️ Envie a nova imagem como 'cemiterio.jpg' no seu repositório GitHub para prosseguirmos!")
    st.info("Dica: você pode fazer upload de '7d44ad-7-revised.jpg' renomeando para 'cemiterio.jpg'.")
    st.stop()

imagem_original = Image.open(arquivo_mapa).convert("RGBA")
W, H = imagem_original.size

# Criar camada para a grade sobreposta
camada_grade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
desenho = ImageDraw.Draw(camada_grade)

largura_casa = (X_FIM - X_INICIO) / COLUNAS
altura_casa = (Y_FIM - Y_INICIO) / LINHAS

# Linhas Verticais
for c in range(COLUNAS + 1):
    x = round(X_INICIO + c * largura_casa)
    desenho.line([(x, Y_INICIO), (x, Y_FIM)], fill=(201, 181, 138, 90), width=1)

# Linhas Horizontais
for r in range(LINHAS + 1):
    y = round(Y_INICIO + r * altura_casa)
    desenho.line([(X_INICIO, y), (X_FIM, y)], fill=(201, 181, 138, 90), width=1)

# Destacar os 45 Pil