from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import requests
from sqlalchemy import create_engine, Column, Integer, String, Text
from sqlalchemy.orm import declarative_base, sessionmaker
from typing import List  # Импорт List для аннотации типов
import os
from dotenv import load_dotenv

# Загрузка переменных окружения
load_dotenv()

# Настройки
NEWS_API_URL = os.getenv("NEWS_API_URL", "https://newsgaming.onrender.com/news/")
LIBRETRANSLATE_URL = os.getenv("LIBRETRANSLATE_URL", "http://localhost:5000")
LIBRETRANSLATE_API_KEY = os.getenv("LIBRETRANSLATE_API_KEY", None)

# Инициализация FastAPI
app = FastAPI()

# Модель для новостей
class NewsItem(BaseModel):
    title: str
    description: str | None
    author: str | None
    pub_date: str | None
    image: str | None
    link: str | None

# Модель для ответа
class NewsResponse(BaseModel):
    id: int
    title: str
    description: str | None
    author: str | None
    pub_date: str | None
    image: str | None
    link: str | None

# Настройка БД (SQLite)
DATABASE_URL = "sqlite:///news.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
Base = declarative_base()

class News(Base):
    __tablename__ = "news"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String)
    description = Column(Text, nullable=True)
    author = Column(String, nullable=True)
    pub_date = Column(String, nullable=True)
    image = Column(String, nullable=True)
    link = Column(String, nullable=True)
    language = Column(String)
    translated_title = Column(String, nullable=True)
    translated_description = Column(Text, nullable=True)
    translated_author = Column(String, nullable=True)

Base.metadata.create_all(bind=engine)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Функция перевода
def translate_text(text: str, source_lang: str, target_lang: str) -> str:
    if not text:
        return text
    try:
        response = requests.post(
            f"{LIBRETRANSLATE_URL}/translate",
            json={
                "q": text,
                "source": source_lang,
                "target": target_lang,
                "format": "text",
                "api_key": LIBRETRANSLATE_API_KEY
            },
            timeout=10
        )
        response.raise_for_status()
        return response.json().get("translatedText", text)
    except Exception as e:
        print(f"Translation error: {e}")
        return text

# Синхронизация новостей
@app.post("/sync-news")
async def sync_news(page: int = 1, limit: int = 10):
    db = SessionLocal()
    try:
        response = requests.get(f"{NEWS_API_URL}?page={page}&limit={limit}", timeout=10)
        response.raise_for_status()
        news_data = response.json().get("data", [])

        for item in news_data:
            exists_en = db.query(News).filter(
                News.title == item["title"],
                News.language == "en"
            ).first()
            if exists_en:
                continue

            db_news_en = News(
                title=item["title"],
                description=item["description"],
                author=item["author"],
                pub_date=item["pub_date"],
                image=item["image"],
                link=item["link"],
                language="en"
            )
            db.add(db_news_en)
            db.flush()

            translated_title = translate_text(item["title"], "en", "ru")
            translated_description = translate_text(item["description"], "en", "ru")
            translated_author = translate_text(item["author"], "en", "ru")

            db_news_ru = News(
                title=item["title"],
                description=item["description"],
                author=item["author"],
                pub_date=item["pub_date"],
                image=item["image"],
                link=item["link"],
                language="ru",
                translated_title=translated_title,
                translated_description=translated_description,
                translated_author=translated_author
            )
            db.add(db_news_ru)

        db.commit()
        return {"message": f"Synced {len(news_data)} news items"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error syncing news: {str(e)}")
    finally:
        db.close()

# Получение новостей
@app.get("/news", response_model=List[NewsResponse])
async def get_news(lang: str = "en", page: int = 1, limit: int = 10):
    db = SessionLocal()
    try:
        offset = (page - 1) * limit
        query = db.query(News).filter(News.language == lang).offset(offset).limit(limit)
        news_items = query.all()
        return [
            NewsResponse(
                id=item.id,
                title=item.translated_title if lang == "ru" and item.translated_title else item.title,
                description=item.translated_description if lang == "ru" and item.translated_description else item.description,
                author=item.translated_author if lang == "ru" and item.translated_author else item.author,
                pub_date=item.pub_date,
                image=item.image,
                link=item.link
            ) for item in news_items
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching news: {str(e)}")
    finally:
        db.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
