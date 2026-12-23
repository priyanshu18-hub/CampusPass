@echo off
echo Starting CampusPass AI Attendance System over HTTPS...
if not exist certs\cert.pem (
    .venv\Scripts\python.exe scripts\generate_cert.py
)
.venv\Scripts\python.exe scripts\seed_demo.py
.venv\Scripts\python.exe -m streamlit run streamlit_app.py --server.address=0.0.0.0 --server.port=8501 --server.sslCertFile=certs\cert.pem --server.sslKeyFile=certs\key.pem
