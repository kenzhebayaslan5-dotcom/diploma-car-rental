"""Жүйені іске қосу: python run.py  →  http://127.0.0.1:5000"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    print("AutoRent іске қосылды:  http://127.0.0.1:5000   (manager / man123)   онлайн брондау: /book/")
    app.run(host="127.0.0.1", port=5000, debug=False)
