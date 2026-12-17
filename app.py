import streamlit as st
from customer_app import main as customer_main
from owner_app import main as owner_main

query_role = st.query_params.get("role", "customer").lower()
default_idx = 1 if query_role == "owner" else 0

role = st.sidebar.radio("Portal", ["Customer", "Owner"], index=default_idx)
st.query_params["role"] = role.lower()

if role == "Customer":
    customer_main()
else:
    owner_main()