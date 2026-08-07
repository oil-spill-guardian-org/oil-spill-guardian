from fastapi import FastAPI

app = FastAPI(title="Oil Spill Guardian API")


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok"}
