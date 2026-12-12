
import streamlit as st
from PIL import Image, ImageDraw
from pathlib import Path

st.set_page_config(
    page_title="Cemitério das Almas",
    page_icon="🪦",
    layout="wide"
)

# Configurações do jogo
COLUNAS = 19
LINHAS = 11

# Área do tabuleiro dentro da imagem original
X_INICIO = 210
X_FIM = 1340
Y_INICIO = 112
Y_FIM = 772

# Pilares: linhas e colunas ímpares (começando do zero)
PILARES = {
    (linha, coluna)
    for linha in range(1, 10, 2)
    for coluna in range(1, 18, 2)
}

st.markdown("""
<style>
.stApp {
    background: #090910;
    color: #e5d9c5;
}
h1, h2, h3 {
    color: #c9b58a;
}
</style>
""", unsafe_allow_html=True)

st.title("🪦 Cemitério das Almas")
st.markdown("### *A última noite dos vivos*")

st.write("🌕 O cemitério está sendo preparado...")

arquivo_mapa = Path("cemiterio.jpg")

if not arquivo_mapa.exists():
    st.error("Não encontrei cemiterio.jpg no repositório.")
    st.stop()

# Carrega o cenário original
imagem = Image.open(arquivo_mapa).convert("RGBA")

# Cria uma camada transparente para a grade
camada = Image.new("RGBA", imagem.size, (0, 0, 0, 0))
desenho = ImageDraw.Draw(camada)

largura_casa = (X_FIM - X_INICIO) / COLUNAS
altura_casa = (Y_FIM - Y_INICIO) / LINHAS

# Desenha os limites das casas
for coluna in range(COLUNAS + 1):
    x = round(X_INICIO + coluna * largura_casa)
    desenho.line(
        [(x, Y_INICIO), (x, Y_FIM)],
        fill=(220, 205, 160, 150),
        width=2
    )

for linha in range(LINHAS + 1):
    y = round(Y_INICIO + linha * altura_casa)
    desenho.line(
        [(X_INICIO, y), (X_FIM, y)],
        fill=(220, 205, 160, 150),
        width=2
    )

# Marca visualmente as 45 casas dos pilares
for linha, coluna in PILARES:
    x1 = round(X_INICIO + coluna * largura_casa)
    y1 = round(Y_INICIO + linha * altura_casa)
    x2 = round(x1 + largura_casa)
    y2 = round(y1 + altura_casa)

    desenho.rectangle(
        [x1 + 2, y1 + 2, x2 - 2, y2 - 2],
        outline=(190, 65, 65, 220),
        width=3
    )

# Junta a grade ao cenário
imagem_final = Image.alpha_composite(imagem, camada)

st.subheader("Mapa do cemitério")
st.image(imagem_final, use_container_width=True)

# Informações da grade
st.divider()
st.subheader("Estrutura do tabuleiro")

col1, col2, col3 = st.columns(3)

with col1:
    st.metric("Colunas", COLUNAS)

with col2:
    st.metric("Linhas", LINHAS)

with col3:
    st.metric("Pilares bloqueados", len(PILARES))

st.success(
    f"Tabuleiro configurado: "
    f"{LINHAS * COLUNAS - len(PILARES)} casas livres "
    f"e {len(PILARES)} pilares."
)

st.caption(
    "As marcações vermelhas identificam as posições "
    "dos pilares indestrutíveis."
)
