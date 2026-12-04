# Хакатон мисис яндекс музыка

Исследуем, как слушатели Яндекс Музыки возвращаются к трекам и помогает ли свежий лайк подобрать следующую рекомендацию. Работаем с Yambda-50M (47,8 млн событий). Методика, результаты, план A/B-теста и описание модели собраны на [сайте проекта](https://yambda-research-docs.nikass-0210.chatgpt.site/#hypothesis). Логистическая регрессия описана как следующий шаг.

## Установка

Нужен Python 3.9–3.12. Команды запускайте из корня репозитория.

```bash
git clone https://github.com/dudberoll/yamda-hackathon.git
cd yamda-hackathon
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Данные

Скачайте файлы [официального релиза Yambda](https://huggingface.co/datasets/yandex/yambda) в корень репозитория. Первые три нужны для сборки базы. Эмбеддинги (~14 ГБ) нужны для экспериментов 07–08 и пересчёта данных дашборда.

```bash
dataset=https://huggingface.co/datasets/yandex/yambda/resolve/4dcfdd370180347ac75f6ece07d76cac196e3da4
curl -fL --retry 3 "$dataset/flat/50m/multi_event.parquet" -o yambda_50m_flat.parquet
curl -fL --retry 3 "$dataset/artist_item_mapping.parquet" -o artist_item_mapping.parquet
curl -fL --retry 3 "$dataset/album_item_mapping.parquet" -o album_item_mapping.parquet
curl -fL --retry 3 "$dataset/embeddings.parquet" -o embeddings.parquet
```

## База и эксперименты

```bash
python database/build.py
python eda.py
python audit_quality.py
python research_yambda.py

python experiments/01_channels/run.py
python experiments/02_returns/run.py
python experiments/03_feedback/run.py
python experiments/04_switching/switching.py
python experiments/05_diversity/run.py
python experiments/06_saturation/run.py
python experiments/07_skip_similarity/run.py
python experiments/08_feedback_similarity/run.py
python experiments/08_feedback_similarity/first_day.py
```

База создаётся в `database/yambda.duckdb`. Эксперименты читают исходные Parquet и сохраняют агрегаты рядом со скриптами. Там же лежат отчёты и результаты исходных прогонов. Структура базы описана в [документации](Документация_датасета_и_БД.md), ранние расчёты собраны в [exploratory](exploratory/README.md).

## Дашборд

[Открыть онлайн](https://yambda-research-docs.nikass-0210.chatgpt.site/#hypothesis-dashboard). Для локального запуска с готовыми агрегатами нужен Node.js 22.12 или новее.

```bash
npm --prefix yambda-docs ci
npm --prefix yambda-docs run dev
```

Чтобы обновить данные и графики после экспериментов, выполните `python yambda-docs/scripts/prepare_hypothesis_dashboard.py` и `python yambda-docs/scripts/render_hypothesis_charts.py`.
