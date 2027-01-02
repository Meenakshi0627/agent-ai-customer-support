import os
import random
import re
import smtplib
import time
from email.message import EmailMessage
from portal.owner_verification import render_owner_verification

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

HINDSIGHT_API_KEY = os.getenv("HINDSIGHT_API_KEY", "").strip()
HINDSIGHT_BASE_URL = os.getenv(
    "HINDSIGHT_BASE_URL",
    "https://api.hindsight.ai",
).strip().strip('"').rstrip("/")
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587").strip() or "587")
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASS = os.getenv("SMTP_PASS", "").strip()

HINDSIGHT_BANK_ID = "customer-support-bank"
OTP_TTL_SECONDS = 600

SENSITIVE_POLICY_PATTERNS = [
    re.compile(
        r"\b(ask|request|require|collect|provide|share|send|enter|submit|give|confirm|verify)"
        r"\b.{0,45}\b(credit\s*card|debit\s*card|card\s*number|card\s*details|cvv|cvc|pin\s*code|"
        r"atm\s*pin|card\s*pin|pin\b|password|passcode|login\s*credentials|otp|one[-\s]*time\s*code|"
        r"ssn|social\s*security|bank\s*account\s*number|routing\s*number|seed\s*phrase|private\s*key)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\b(pay\s*(with|via|by)\s*(gift\s*card|crypto|bitcoin|wire\s*transfer)|"
        r"send\s*(a\s*)?gift\s*card|share\s*(your\s*)?(password|pin|cvv|card\s*number))\b",
        re.IGNORECASE,
    ),
]

NEGATION_PREFIX_RE = re.compile(
    r"\b(never|not|don'?t|do\s+not|cannot|can'?t|must\s+not|should\s+not|shouldn'?t|avoid|prohibit(?:ed)?)\b",
    re.IGNORECASE,
)


def normalize_company_id(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def normalize_email(value: str) -> str:
    return value.strip().lower()


def is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()))


def detect_sensitive_prompt(text: str) -> str | None:
    if not text:
        return None
    for pattern in SENSITIVE_POLICY_PATTERNS:
        for match in pattern.finditer(text):
            clause_before = re.split(r"[.!?\n]", text[: match.start()])[-1][-40:]
            if NEGATION_PREFIX_RE.search(clause_before):
                continue
            return match.group(0).strip()
    return None


def generate_otp() -> str:
    return str(random.SystemRandom().randint(100000, 999999))


def send_otp_email(recipient_email: str, otp_code: str) -> tuple[bool, str]:
    if not SMTP_USER or not SMTP_PASS:
        return False, "SMTP_USER and SMTP_PASS must be configured in your .env file."

    msg = EmailMessage()
    msg["Subject"] = f"Your Business Owner Portal Verification Code: {otp_code}"
    msg["From"] = SMTP_USER
    msg["To"] = recipient_email
    msg.set_content(
        f"Hello,\n\n"
        f"Your 6-digit verification code for the Business Owner Portal is:\n\n"
        f"    {otp_code}\n\n"
        f"This code expires in 10 minutes. If you did not request it, you may ignore this email.\n"
    )

    try:
        if SMTP_PORT == 465:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                server.login(SMTP_USER, SMTP_PASS)
                server.send_message(msg)
        else:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(SMTP_USER, SMTP_PASS)
                server.send_message(msg)
        return True, f"6-digit OTP sent to {recipient_email}."
    except smtplib.SMTPAuthenticationError:
        return False, "SMTP authentication failed. Check SMTP_USER and SMTP_PASS (or App Password)."
    except (smtplib.SMTPException, OSError) as exc:
        return False, f"Failed to send email via SMTP: {exc}"


def _hindsight_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {HINDSIGHT_API_KEY}",
        "Content-Type": "application/json",
    }


def _hindsight_request(
    method: str,
    bank_subpath: str,
    payload: dict | None = None,
) -> tuple[bool, dict | list | str]:
    if not HINDSIGHT_API_KEY:
        return False, "HINDSIGHT_API_KEY is missing in your .env file."

    url = f"{HINDSIGHT_BASE_URL}/v1/default/banks/{HINDSIGHT_BANK_ID}{bank_subpath}"

    try:
        resp = requests.request(
            method=method,
            url=url,
            headers=_hindsight_headers(),
            json=payload,
            timeout=25,
        )
        if not resp.ok:
            return False, f"Hindsight HTTP {resp.status_code}: {resp.text[:500]}"
        if not resp.text.strip():
            return True, {}
        return True, resp.json()
    except requests.RequestException as exc:
        return False, f"Hindsight connection error: {exc}"
    except ValueError as exc:
        return False, f"Invalid Hindsight response: {exc}"


def ensure_hindsight_bank() -> tuple[bool, str]:
    if st.session_state.get("owner_hindsight_bank_ready"):
        return True, ""
    ok, res = _hindsight_request(
        "PUT",
        "",
        {
            "name": "Multi-Tenant Customer Support Bank",
            "background": (
                "Stores isolated company support policies and per-customer support "
                "interactions, resolutions, and lessons keyed by company_id and customer_email."
            ),
        },
    )
    if ok:
        st.session_state["owner_hindsight_bank_ready"] = True
        return True, ""
    return False, str(res)


def hindsight_retain(content: str, context: str, metadata: dict, tags: list[str]) -> tuple[bool, str]:
    ensure_hindsight_bank()
    payload = {
        "items": [
            {
                "content": content,
                "context": context,
                "metadata": metadata,
                "tags": tags,
            }
        ]
    }
    ok, res = _hindsight_request("POST", "/memories", payload)
    if not ok and "tags" in str(res).lower():
        payload["items"][0].pop("tags", None)
        ok, res = _hindsight_request("POST", "/memories", payload)
    if not ok:
        return False, str(res)
    return True, "Saved to Hindsight."


def apply_editorial_css() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background-color: #FAF8F5;
            color: #1F2421;
        }
        [data-testid="stHeader"] {
            background-color: #FAF8F5;
            border-bottom: 1px solid #E6E2DA;
        }
        .block-container {
            max-width: 920px;
            padding-top: 2.2rem;
            padding-bottom: 3rem;
        }
        h1, h2, h3, h4, p, label, span, div {
            color: #1F2421;
        }
        .editorial-subtitle {
            color: #5C645F !important;
            font-size: 1rem;
            margin-top: -0.4rem;
            margin-bottom: 1.4rem;
        }
        .editorial-card {
            background-color: #FFFFFF;
            border: 1px solid #E6E2DA;
            border-radius: 10px;
            padding: 1.25rem 1.4rem;
            margin-bottom: 1rem;
        }
        .editorial-muted {
            color: #5C645F !important;
            font-size: 0.9rem;
        }
        .badge-accent {
            display: inline-block;
            background-color: #0F766E14;
            color: #0F766E !important;
            border: 1px solid #0F766E40;
            border-radius: 6px;
            padding: 0.18rem 0.55rem;
            font-size: 0.82rem;
            font-weight: 600;
        }
        .badge-highlight {
            display: inline-block;
            background-color: #C26D1F14;
            color: #C26D1F !important;
            border: 1px solid #C26D1F45;
            border-radius: 6px;
            padding: 0.18rem 0.55rem;
            font-size: 0.82rem;
            font-weight: 600;
        }
        div.stButton > button {
            background-color: #0F766E;
            color: #FFFFFF !important;
            border: 1px solid #0F766E;
            border-radius: 8px;
            padding: 0.45rem 1rem;
            font-weight: 600;
        }
        div.stButton > button:hover {
            background-color: #0B5D57;
            border-color: #0B5D57;
            color: #FFFFFF !important;
        }
        div.stButton > button p {
            color: #FFFFFF !important;
        }
        div[data-baseweb="input"] > div,
        div[data-baseweb="textarea"] > div,
        div[data-baseweb="select"] > div {
            background-color: #FFFFFF !important;
            border: 1px solid #E6E2DA !important;
            border-radius: 8px !important;
            color: #1F2421 !important;
        }
        code {
            color: #C26D1F !important;
            background-color: #FAF8F5 !important;
            border: 1px solid #E6E2DA;
            padding: 0.1rem 0.35rem;
            border-radius: 4px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def init_owner_state() -> None:
    defaults = {
        "owner_otp_code": None,
        "owner_otp_email": None,
        "owner_otp_expires": 0.0,
        "owner_verified_email": None,
        "owner_saved_policies": {},
        "owner_hindsight_bank_ready": False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def render_owner_otp(email_value: str) -> bool:
    norm_email = normalize_email(email_value)

    if st.session_state.owner_verified_email and st.session_state.owner_verified_email != norm_email:
        st.session_state.owner_verified_email = None

    if st.session_state.owner_verified_email == norm_email and norm_email:
        st.markdown(
            f'<span class="badge-accent">Verified Owner: {norm_email}</span>',
            unsafe_allow_html=True,
        )
        return True

    col_send, col_code, col_verify = st.columns([1.2, 1.4, 1.0])
    with col_send:
        if st.button("Send 6-Digit OTP", key="owner_send_otp_btn", use_container_width=True):
            if not is_valid_email(norm_email):
                st.error("Enter a valid owner email address before requesting an OTP.")
            else:
                otp = generate_otp()
                ok, info = send_otp_email(norm_email, otp)
                if ok:
                    st.session_state.owner_otp_code = otp
                    st.session_state.owner_otp_email = norm_email
                    st.session_state.owner_otp_expires = time.time() + OTP_TTL_SECONDS
                    st.success(info)
                else:
                    st.error(info)

    with col_code:
        entered_otp = st.text_input(
            "Enter 6-Digit OTP",
            key="owner_otp_input",
            max_chars=6,
            placeholder="000000",
            label_visibility="collapsed",
        )

    with col_verify:
        if st.button("Verify OTP", key="owner_verify_otp_btn", use_container_width=True):
            if not st.session_state.owner_otp_code or st.session_state.owner_otp_email != norm_email:
                st.error("Request an OTP for this exact owner email address first.")
            elif time.time() > st.session_state.owner_otp_expires:
                st.error("This OTP has expired. Please request a new one.")
            elif entered_otp.strip() == st.session_state.owner_otp_code:
                st.session_state.owner_verified_email = norm_email
                st.session_state.owner_otp_code = None
                st.rerun()
            else:
                st.error("Incorrect 6-digit OTP.")

    return False


def render_owner_portal() -> None:
    st.markdown(
        '<div class="editorial-card">'
        "<h3>Business Owner Portal</h3>"
        '<p class="editorial-muted">Verify your owner email via 6-digit OTP and publish isolated '
        "products, FAQs, and return policies into Hindsight memory.</p>"
        "</div>",
        unsafe_allow_html=True,
    )

    col_name, col_email = st.columns(2)
    with col_name:
        company_name = st.text_input(
            "Company Name",
            placeholder="e.g., Northwind Goods",
            key="owner_company_name",
        )
    with col_email:
        owner_email = st.text_input(
            "Owner Email",
            placeholder="owner@company.com",
            key="owner_email_input",
        )

    company_id = normalize_company_id(company_name) if company_name.strip() else ""
    if company_id:
        st.markdown(
            f'<span class="badge-highlight">Normalized company_id: {company_id}</span>',
            unsafe_allow_html=True,
        )

    st.write("")
    owner_verified = render_owner_otp(owner_email)
    if owner_verified:
        owner_email_for_verify = (
            st.session_state.get("owner_verified_email")
            or owner_email
            or ""
        )
        company_name_for_verify = st.session_state.get("company_name", "")
        is_verified = render_owner_verification(
            owner_email=owner_email_for_verify,
            default_business_name=company_name_for_verify,
        )
        if not is_verified:
            return
    st.write("")
    policies_text = st.text_area(
        "Company Products, FAQs, Return & Support Policies",
        height=220,
        placeholder=(
            "Describe your products, warranty coverage, shipping timelines, return/refund rules, "
            "and common FAQs. Do NOT include requests for card numbers, PINs, or passwords."
        ),
        key="owner_policies_text",
    )

    if st.button("Save Policies to Hindsight", key="save_policies_btn"):
        norm_owner_email = normalize_email(owner_email)
        if not company_id:
            st.error("Please enter a valid Company Name.")
            return
        if not owner_verified or st.session_state.owner_verified_email != norm_owner_email:
            st.error("Please verify your Owner Email with the 6-digit OTP first.")
            return
        if not policies_text.strip():
            st.error("Please enter your company products, FAQs, and support policies.")
            return

        flagged = detect_sensitive_prompt(policies_text)
        if flagged:
            st.error(
                f"Policy blocked for customer safety: detected sensitive credential/scam pattern "
                f'("{flagged}"). Policies must never ask for card numbers, CVVs, PINs, passwords, or gift-card payments.'
            )
            return

        memory_content = (
            f"[COMPANY_POLICY] company_id={company_id} | company_name={company_name.strip()} | "
            f"owner_email={norm_owner_email}\n"
            f"{policies_text.strip()}"
        )
        ok, msg = hindsight_retain(
            content=memory_content,
            context=f"Company support policy and FAQ knowledge base for {company_id}",
            metadata={
                "record_type": "company_policy",
                "company_id": company_id,
                "company_name": company_name.strip(),
                "owner_email": norm_owner_email,
            },
            tags=[f"company:{company_id}", "type:company_policy"],
        )
        if ok:
            st.session_state.owner_saved_policies[company_id] = memory_content
            st.success("Company policies saved to Hindsight memory.")
            st.info(
                f"Share this `company_id` with your customers so they can access support: `{company_id}`"
            )
        else:
            st.error(f"Could not save policies to Hindsight: {msg}")


def main() -> None:
    st.set_page_config(
        page_title="Query Link — Owner Portal",
        page_icon="agent_icon.jpeg",
        layout="centered",
    )
    init_owner_state()
    apply_editorial_css()

    st.title("Query Link — Owner Portal")
    st.markdown(
        '<p class="editorial-subtitle">Dedicated business policy & knowledge management portal powered by Hindsight.</p>',
        unsafe_allow_html=True,
    )
    render_owner_portal()


if __name__ == "__main__":
    main()