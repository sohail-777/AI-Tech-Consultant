import uvicorn
from kb.api import create_app

app = create_app(start_scheduler=True)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
