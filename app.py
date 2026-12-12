
import streamlit as st

st.set_page_config(
    page_title="Cemitério das Almas",
    page_icon="🪦",
    layout="wide"
)

st.markdown("""
<style>
.stApp {
    background: linear-gradient(180deg, #080910, #171326);
    color: #e5d9c5;
}

h1 {
    color: #c9b58a;
    text-align: center;
    font-family: Georgia, serif;
}

.subtitle {
    color: #a99bbd;
    text-align: center;
    font-size: 18px;
}
</style>
""", unsafe_allow_html=True)

st.title("🪦 Cemitério das Almas")
st.markdown(
    '<p class="subtitle">A última noite dos vivos</p>',
    unsafe_allow_html=True
)

st.divider()

st.markdown("### 🌕 A noite está apenas começando...")

st.write(
    "Duas almas entrarão neste cemitério. "
    "Uma conhece os seus segredos. "
    "A outra precisará sobreviver para encontrar a saída."
)

col1, col2 = st.columns(2)

with col1:
    st.subheader("☠️ Necromante")
    st.write("Prepare o cemitério e esconda seus perigos.")

with col2:
    st.subheader("🗡️ Caçador dos Mortos")
    st.write("Explore o cemitério, descubra os segredos e sobreviva.")

st.divider()

st.info("O cemitério ainda está sendo construído...")

