# 網頁服務（gunicorn wsgi:app）。DR_PORTAL_API=1（rallydrs-portal-api.service）時 create_app 建立平台入口的內部 API
# （只有 /v1/*，見 app/portal/api.py）
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
