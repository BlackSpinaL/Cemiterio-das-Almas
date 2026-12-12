
import streamlit as st
from PIL import Image

st.set_page_config(
    page_title="Cemitério das Almas",
    page_icon="🪦",
    layout="wide"
)

st.title("🪦 Cemitério das Almas")
st.markdown("### *A última noite dos vivos*")

st.markdown("""
<style>
.stApp {
    background: #090910;
    color: #e5d9c5;
}
h1, h3 {
    color: #c9b58a;
}
</style>
""", unsafe_allow_html=True)

st.write("🌕 O cemitério aguarda suas almas...")

try:
    mapa = Image.open("cemiterio.jpg")
    st.image(mapa, use_container_width=True)
except FileNotFoundError:
    st.error("Não encontrei o arquivo cemiterio.jpg.")

st.caption("Mapa do Cemitério das Almas")
