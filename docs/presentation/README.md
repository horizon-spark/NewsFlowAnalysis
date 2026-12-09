# Презентация NewsFlow Analyzer

Оформление — Guardian-inspired: белый фон, тёмно-синий масthead, синий как
основной цвет и серые нейтрали. Семантические статусы в интерфейсе сохраняют
исходные цвета, остальная графика — синяя. Шрифты — наборные заголовки и
системные стеки.

- `NewsFlowAnalyzer_presentation.pptx` — редактируемая презентация, 16:9, 9 слайдов.
- `NewsFlowAnalyzer_presentation.pdf` — версия для показа без PowerPoint.
- `speech.md` — текст выступления на 5–7 минут, короткий вариант и ответы на вопросы.
- `screenshots/` — скриншоты интерфейса, использованные в слайдах.
- `build_presentation.py` — сборка PPTX из скриншотов.

Пересобрать презентацию:

```bash
uv run --with python-pptx python docs/presentation/build_presentation.py
```

Конвертировать в PDF (если установлен LibreOffice):

```bash
cd docs/presentation
libreoffice --headless --convert-to pdf NewsFlowAnalyzer_presentation.pptx
```
