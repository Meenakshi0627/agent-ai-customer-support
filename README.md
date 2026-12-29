Multi-Tenant AI Customer Support SaaS

An AI-powered customer support platform designed to help multiple businesses manage customer queries through intelligent, company-specific AI assistance.

🚀 Project Overview

Multi-Tenant AI Customer Support SaaS is a web-based application that provides automated customer support for multiple businesses using AI and persistent memory.

Unlike a general-purpose chatbot, this application provides answers based on each business's own policies and information, helping customers receive relevant and consistent support.

The platform contains two main portals:

1. Business Owner Portal

- Business owners can enter their business details.
- Email OTP verification for authentication.
- Add and manage company-specific policies.
- Store business policies in Hindsight AI memory.
- Maintain separate business information.

2. Customer Portal

- Customers can select the business they need support from.
- Email OTP verification.
- Interact with an AI-powered customer support chatbot.
- Receive answers based on the selected company's policies.
- Share supporting information such as order IDs and product images when required.

✨ Key Features

- Multi-Tenant Architecture: Supports multiple businesses with isolated company-specific information.
- AI-Powered Support: Generates contextual responses using large language models.
- Persistent AI Memory: Uses Hindsight to store and retrieve business policies.
- Email OTP Authentication: Provides email-based verification.
- Policy-Based Responses: Answers customer questions using relevant business policies.
- Evidence-Based Support: Supports customer-provided information such as order IDs and images.
- Customer Privacy: Designed to keep business and customer contexts separated.

🛠️ Tech Stack

Technology| Purpose
Python| Backend programming
Streamlit| Web application interface
Hindsight AI| Persistent memory
Groq API| AI model integration
Gmail SMTP| Email OTP verification
Requests| API communication
Python-dotenv| Environment configuration

🏗️ System Architecture

Business Owner Portal
↓
Business Details and Policies
↓
Hindsight AI Memory
↓
Company-Specific Memory Retrieval
↓
Customer Portal
↓
AI Customer Support Chatbot
↓
Contextual Customer Responses

⚙️ Installation and Setup

1. Clone the repository

git clone https://github.com/Meenakshi0627/agent-ai-customer-support.git

2. Navigate to the project directory

cd agent-ai-customer-support

3. Install dependencies

pip install -r requirements.txt

4. Configure environment variables

Create a ".env" file and add your required API credentials and configuration.

GROQ_API_KEY=your_api_key
HINDSIGHT_API_KEY=your_api_key
EMAIL_USER=your_email
EMAIL_PASSWORD=your_app_password

Use the exact variable names required by your application. Never upload actual API keys or email passwords to GitHub.

5. Run the application

python -m streamlit run app.py

🎯 Problem Statement

Traditional customer support systems often require businesses to manually respond to repetitive customer queries. General AI chatbots may also provide answers that are not aligned with a particular company's policies.

This project addresses these challenges by providing a multi-tenant AI customer support solution where each business maintains its own policies and customers receive context-aware responses.

🔮 Future Enhancements

- Business verification for different types of businesses.
- Live order and complaint tracking.
- Improved image and document understanding.
- Advanced customer issue management.
- Enhanced business policy management.
- Improved analytics dashboard for business owners.

👩‍💻 Developer

Developed by: Meenakshi Balla

GitHub: "Meenakshi0627" (https://github.com/Meenakshi0627)

---

Building smarter and more reliable customer support experiences with AI.
