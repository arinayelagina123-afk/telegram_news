import unittest
from datetime import datetime, timezone

from app.ai.generator import build_prompt, clean_text
from app.schemas.news import NewsItemCreate


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.news = NewsItemCreate(
            id='site:test',
            title='Тестовая новость',
            summary='Короткое описание новости',
            source='Example',
            published_at=datetime(2026, 12, 13, tzinfo=timezone.utc),
        )

    def test_build_prompt_uses_news_data(self):
        prompt = build_prompt(self.news)
        self.assertIn('Тестовая новость', prompt)
        self.assertIn('Короткое описание новости', prompt)

    def test_build_prompt_accepts_custom_instruction(self):
        prompt = build_prompt(self.news, 'Сделай пост на 100 слов')
        self.assertIn('Сделай пост на 100 слов', prompt)


class CleanTextTests(unittest.IsolatedAsyncioTestCase):
    async def test_clean_text_removes_markdown_bold_and_fences(self):
        text = await clean_text('## Заголовок\n\n**Текст**\n```код```')
        self.assertNotIn('**', text)
        self.assertNotIn('```', text)
        self.assertIn('Заголовок', text)


if __name__ == '__main__':
    unittest.main()
