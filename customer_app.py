import json
import os
import random
import re
import smtplib
import time
from email.message import EmailMessage

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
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
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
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
    msg["Subject"] = f"Your Customer Support Verification Code: {otp_code}"
    msg["From"] = SMTP_USER
    msg["To"] = recipient_email
    msg.set_content(
        f"Hello,\n\n"
        f"Your 6-digit verification code for the Customer Support Portal is:\n\n"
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
    if st.session_state.get("customer_hindsight_bank_ready"):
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
        st.session_state["customer_hindsight_bank_ready"] = True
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


def _extract_recall_items(raw: dict | list) -> list[dict]:
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        for key in ("results", "memories", "items", "data"):
            val = raw.get(key)
            if isinstance(val, list):
                return [item for item in val if isinstance(item, dict)]
    return []


def _matches_tenant(
    item: dict,
    company_id: str,
    customer_email: str | None = None,
    record_type: str | None = None,
) -> bool:
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    text = str(item.get("text") or item.get("content") or "")

    meta_company = str(meta.get("company_id", "")).strip().lower()
    if meta_company:
        if meta_company != company_id:
            return False
    elif f"company_id={company_id}" not in text.lower():
        return False

    if record_type:
        meta_type = str(meta.get("record_type", "")).strip().lower()
        if meta_type and meta_type != record_type:
            return False

    if customer_email:
        meta_email = str(meta.get("customer_email", "")).strip().lower()
        if meta_email:
            if meta_email != customer_email:
                return False
        elif f"customer_email={customer_email}" not in text.lower():
            return False

    return True


def hindsight_recall(
    query: str,
    company_id: str,
    customer_email: str | None = None,
    record_type: str | None = None,
    tags: list[str] | None = None,
    max_tokens: int = 2048,
) -> tuple[bool, list[str], str]:
    ensure_hindsight_bank()
    payload: dict = {
        "query": query,
        "budget": "mid",
        "max_tokens": max_tokens,
    }
    if tags:
        payload["tags"] = tags
        payload["tags_match"] = "all"

    ok, res = _hindsight_request("POST", "/memories/recall", payload)
    if not ok and tags:
        payload.pop("tags", None)
        payload.pop("tags_match", None)
        ok, res = _hindsight_request("POST", "/memories/recall", payload)

    if not ok:
        return False, [], str(res)

    items = _extract_recall_items(res)
    filtered = []
    for item in items:
        if _matches_tenant(item, company_id, customer_email=customer_email, record_type=record_type):
            content = str(item.get("text") or item.get("content") or "").strip()
            if content and content not in filtered:
                filtered.append(content)
    return True, filtered, ""


def strip_thinking_tags(text: str) -> str:
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.strip()


def call_groq_support_agent(
    model_name: str,
    company_id: str,
    customer_name: str,
    customer_email: str,
    company_policies: list[str],
    customer_history: list[str],
    chat_history: list[dict[str, str]],
    user_message: str,
    has_photo: bool = False,
) -> tuple[bool, str, str, str]:
    if not GROQ_API_KEY:
        return False, "", "", "GROQ_API_KEY is missing in your .env file."

    policy_block = (
        "\n\n---\n\n".join(company_policies)
        if company_policies
        else "No saved company policies found in memory for this company_id."
    )
    history_block = (
        "\n\n---\n\n".join(customer_history)
        if customer_history
        else "No prior interaction history found for this customer."
    )
    photo_note = (
        "The customer attached a product photo in the portal UI for reference."
        if has_photo
        else "No photo was attached."
    )

    system_prompt = (
        f"You are the autonomous AI Customer Support Specialist for company_id '{company_id}'.\n"
        f"Current verified customer: {customer_name} ({customer_email}).\n"
        f"Attachment status: {photo_note}\n\n"
        "STRICT RULES:\n"
        "1. Rely strictly on the retrieved Company Policies and Customer History below. Never invent policies, refunds, or pricing not supported by the context.\n"
        "2. If a policy does not cover something, state clearly what is unknown and offer a safe next step.\n"
        "3. SECURITY: NEVER ask the customer for credit/debit card numbers, CVV, PINs, passwords, passcodes, OTPs, SSNs, or bank account credentials.\n"
        "4. Maintain strict tenant isolation for this company and customer only.\n"
        "5. Respond ONLY with a valid JSON object containing exactly two string keys:\n"
        '   {"reply": "<helpful, warm, concise customer-facing response>", '
        '"lesson": "<1-2 sentence factual summary of the issue, resolution given, and reusable support lesson>"}\n\n'
        f"COMPANY POLICIES & FAQS ({company_id}):\n{policy_block}\n\n"
        f"CUSTOMER PAST HISTORY & LESSONS ({customer_email}):\n{history_block}"
    )

    messages = [{"role": "system", "content": system_prompt}]
    for msg in chat_history[-10:]:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_message})

    try:
        resp = requests.post(
            GROQ_CHAT_URL,
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": model_name,
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": 1200,
            },
            timeout=45,
        )
        if not resp.ok:
            return False, "", "", f"Groq HTTP {resp.status_code}: {resp.text[:300]}"
        data = resp.json()
        raw_content = data["choices"][0]["message"]["content"]
    except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
        return False, "", "", f"Groq API error: {exc}"

    cleaned = strip_thinking_tags(raw_content)
    reply_text = cleaned
    lesson_text = f"Addressed customer inquiry: {user_message[:120]}"

    json_candidate = cleaned
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fenced:
        json_candidate = fenced.group(1)
    else:
        brace_match = re.search(r"(\{.*\})", cleaned, flags=re.DOTALL)
        if brace_match:
            json_candidate = brace_match.group(1)

    try:
        parsed = json.loads(json_candidate)
        if isinstance(parsed, dict) and parsed.get("reply"):
            reply_text = str(parsed["reply"]).strip()
            if parsed.get("lesson"):
                lesson_text = str(parsed["lesson"]).strip()
    except json.JSONDecodeError:
        pass

    flagged = detect_sensitive_prompt(reply_text)
    if flagged:
        reply_text = (
            "For your security, please do not share sensitive financial or account credentials "
            "such as card numbers, PINs, or passwords here. Let me know how else I can help with your request."
        )
        lesson_text = "Blocked response containing sensitive credential prompt per security policy."

    return True, reply_text, lesson_text, ""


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
        [data-testid="stChatMessage"] {
            background-color: #FFFFFF;
            border: 1px solid #E6E2DA;
            border-radius: 10px;
            padding: 0.85rem 1rem;
            margin-bottom: 0.65rem;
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


def init_customer_state() -> None:
    defaults = {
        "customer_otp_code": None,
        "customer_otp_email": None,
        "customer_otp_expires": 0.0,
        "customer_verified_email": None,
        "customer_chat_threads": {},
        "customer_hindsight_bank_ready": False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def render_customer_otp(email_value: str) -> bool:
    norm_email = normalize_email(email_value)

    if st.session_state.customer_verified_email and st.session_state.customer_verified_email != norm_email:
        st.session_state.customer_verified_email = None

    if st.session_state.customer_verified_email == norm_email and norm_email:
        st.markdown(
            f'<span class="badge-accent">Verified Customer: {norm_email}</span>',
            unsafe_allow_html=True,
        )
        return True

    col_send, col_code, col_verify = st.columns([1.2, 1.4, 1.0])
    with col_send:
        if st.button("Send 6-Digit OTP", key="customer_send_otp_btn", use_container_width=True):
            if not is_valid_email(norm_email):
                st.error("Enter a valid customer email address before requesting an OTP.")
            else:
                otp = generate_otp()
                ok, info = send_otp_email(norm_email, otp)
                if ok:
                    st.session_state.customer_otp_code = otp
                    st.session_state.customer_otp_email = norm_email
                    st.session_state.customer_otp_expires = time.time() + OTP_TTL_SECONDS
                    st.success(info)
                else:
                    st.error(info)

    with col_code:
        entered_otp = st.text_input(
            "Enter 6-Digit OTP",
            key="customer_otp_input",
            max_chars=6,
            placeholder="000000",
            label_visibility="collapsed",
        )

    with col_verify:
        if st.button("Verify OTP", key="customer_verify_otp_btn", use_container_width=True):
            if not st.session_state.customer_otp_code or st.session_state.customer_otp_email != norm_email:
                st.error("Request an OTP for this exact customer email address first.")
            elif time.time() > st.session_state.customer_otp_expires:
                st.error("This OTP has expired. Please request a new one.")
            elif entered_otp.strip() == st.session_state.customer_otp_code:
                st.session_state.customer_verified_email = norm_email
                st.session_state.customer_otp_code = None
                st.rerun()
            else:
                st.error("Incorrect 6-digit OTP.")

    return False


def render_customer_portal() -> None:
    st.markdown(
        '<div class="editorial-card">'
        "<h3>Customer Support Portal</h3>"
        '<p class="editorial-muted">Verify your email to start an autonomous AI support session '
        "grounded in your company's policies and your personal interaction history.</p>"
        "</div>",
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        company_input = st.text_input(
            "Company Name (or company_id)",
            placeholder="e.g., Northwind Goods",
            key="cust_company_input",
        )
    with col2:
        customer_name = st.text_input(
            "Customer Name",
            placeholder="Your full name",
            key="cust_name_input",
        )
    with col3:
        customer_email = st.text_input(
            "Customer Email",
            placeholder="you@example.com",
            key="cust_email_input",
        )

    company_id = normalize_company_id(company_input) if company_input.strip() else ""
    norm_cust_email = normalize_email(customer_email)

    if company_id:
        st.markdown(
            f'<span class="badge-highlight">Tenant company_id: {company_id}</span>',
            unsafe_allow_html=True,
        )

    customer_verified = render_customer_otp(customer_email)
    st.divider()

    if not (company_id and customer_name.strip() and customer_verified):
        st.info(
            "Enter Company Name / company_id, Customer Name, and complete 6-digit Email OTP verification to open support chat."
        )
        return

    thread_key = f"{company_id}::{norm_cust_email}"
    if thread_key not in st.session_state.customer_chat_threads:
        st.session_state.customer_chat_threads[thread_key] = []

    thread = st.session_state.customer_chat_threads[thread_key]
    for msg in thread:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    photo_choice = st.radio(
        "Product Photo:",
        ["None", "Camera", "Upload Photo"],
        horizontal=True,
        key="cam_photo_choice",
    )

    product_photo = None
    if photo_choice == "Camera":
        product_photo = st.camera_input("Take photo", key="cam_input")
    elif photo_choice == "Upload Photo":
        product_photo = st.file_uploader(
            "Upload photo", type=["png", "jpg", "jpeg"], key="photo_upload"
        )

    if product_photo is not None:
        st.image(product_photo, caption="Product Photo", use_container_width=True)

    user_prompt = st.chat_input(f"Ask {company_id} support a question...")
    if not user_prompt:
        return

    flagged_user = detect_sensitive_prompt(user_prompt)
    if flagged_user:
        st.warning(
            "Please do not include or request sensitive credentials (card numbers, PINs, passwords, OTPs) in support chat."
        )
        return

    thread.append({"role": "user", "content": user_prompt})
    with st.chat_message("user"):
        st.markdown(user_prompt)

    with st.chat_message("assistant"):
        with st.spinner("Recalling company policies & customer history..."):
            ok_pol, recalled_policies, err_pol = hindsight_recall(
                query=f"company_id={company_id} products FAQs return support policies {user_prompt}",
                company_id=company_id,
                record_type="company_policy",
                tags=[f"company:{company_id}", "type:company_policy"],
            )
            if not ok_pol:
                st.warning(f"Policy recall note: {err_pol}")

            ok_hist, recalled_history, err_hist = hindsight_recall(
                query=f"company_id={company_id} customer_email={norm_cust_email} {user_prompt}",
                company_id=company_id,
                customer_email=norm_cust_email,
                record_type="customer_interaction",
                tags=[f"company:{company_id}", f"customer:{norm_cust_email}"],
            )
            if not ok_hist:
                st.warning(f"Customer history recall note: {err_hist}")

            ok_llm, reply_text, lesson_text, err_llm = call_groq_support_agent(
                model_name=DEFAULT_GROQ_MODEL,
                company_id=company_id,
                customer_name=customer_name.strip(),
                customer_email=norm_cust_email,
                company_policies=recalled_policies,
                customer_history=recalled_history,
                chat_history=thread[:-1],
                user_message=user_prompt,
                has_photo=product_photo is not None,
            )

            if not ok_llm:
                st.error(err_llm)
                return

            st.markdown(reply_text)
            thread.append({"role": "assistant", "content": reply_text})

            interaction_memory = (
                f"[CUSTOMER_INTERACTION] company_id={company_id} | customer_email={norm_cust_email} | "
                f"customer_name={customer_name.strip()}\n"
                f"Customer Message: {user_prompt}\n"
                f"Support Reply: {reply_text}\n"
                f"Resolution & Lesson: {lesson_text}"
            )
            ok_save, save_msg = hindsight_retain(
                content=interaction_memory,
                context=f"Support interaction and resolution lesson for {norm_cust_email} at {company_id}",
                metadata={
                    "record_type": "customer_interaction",
                    "company_id": company_id,
                    "customer_email": norm_cust_email,
                    "customer_name": customer_name.strip(),
                },
                tags=[
                    f"company:{company_id}",
                    f"customer:{norm_cust_email}",
                    "type:interaction",
                ],
            )
            if not ok_save:
                st.warning(
                    f"Reply shown, but failed to save interaction to Hindsight: {save_msg}"
                )


def main() -> None:
    st.set_page_config(
        page_title="Query Link — Customer Portal",
        page_icon="agent_icon.jpeg",
        layout="centered",
    )
    init_customer_state()
    apply_editorial_css()

    st.title("Query Link — Customer Portal")
    st.markdown(
        '<p class="editorial-subtitle">Dedicated customer support portal grounded in verified company policies & personal memory.</p>',
        unsafe_allow_html=True,
    )
    render_customer_portal()


if __name__ == "__main__":
    main()