import streamlit as st
from utils.db_service import get_verification, save_verification

REG_TYPES = [
    "Udyam Registration",
    "Udyam Assist",
    "GSTIN",
    "Other applicable business registration",
    "Manual verification (small / home-based / no formal registration)",
]


def render_owner_verification(owner_email: str, default_business_name: str = "") -> bool:
    """
    DB-only Business Identity Verification gate before Business Policy Dashboard.
    Returns True only when status in DB is 'Verified'.
    """
    st.markdown("### Business Identity Verification")
    st.caption(
        "Submit your business details for review. "
        "Note: This workspace does not perform live government verification; "
        "access unlocks only after database status is set to Verified."
    )

    business_name = st.text_input(
        "Business Name",
        value=default_business_name,
        placeholder="e.g., Northwind Goods / Sri Sai Medicals / Home Bakers",
        key="owner_verify_biz_name",
    )

    st.text_input(
        "Verified Owner Email",
        value=owner_email,
        disabled=True,
        key="owner_verify_email_readonly",
    )

    existing = get_verification(business_name, owner_email) if business_name.strip() else None
    current_status = existing["status"] if existing else None

    reg_type = st.selectbox(
        "Business Registration Type",
        options=REG_TYPES,
        index=REG_TYPES.index(existing["reg_type"]) if existing and existing["reg_type"] in REG_TYPES else 0,
        key="owner_verify_reg_type",
    )

    reg_number = st.text_input(
        "Registration Number (optional for manual verification)",
        value=existing["reg_number"] if existing else "",
        placeholder="e.g., UDYAM-AP-00-0000000 or 27AAAAA0000A1Z5",
        key="owner_verify_reg_number",
    )

    is_already_verified = current_status == "Verified"

    if st.button(
        "Already Verified in Database" if is_already_verified else "Submit for Verification (Pending)",
        type="primary",
        use_container_width=True,
        disabled=is_already_verified,
        key="btn_submit_pending",
    ):
        if not business_name.strip():
            st.warning("Please enter Business Name first.")
        elif current_status == "Verified":
            st.info("This business is already Verified in the database.")
        else:
            save_verification(
                business_name=business_name,
                owner_email=owner_email,
                reg_type=reg_type,
                reg_number=reg_number,
                status="Pending",
                note="Submitted; awaiting database approval.",
            )
            st.rerun()

    if existing:
        status = existing["status"]
        st.divider()
        st.markdown(f"**Database Status:** `{status}`")
        st.write(f"**Registration Type:** {existing['reg_type']}")
        if existing["reg_number"]:
            st.write(f"**Registration Number:** {existing['reg_number']}")
        if existing["note"]:
            st.caption(existing["note"])

        if status == "Verified":
            st.success("Verified in database. Business Policy Dashboard is unlocked.")
            return True
        if status == "Rejected":
            st.error("Rejected in database. Update details and resubmit for review.")
            return False

    st.info("Pending approval in database. Policy Dashboard remains locked.")
    return False