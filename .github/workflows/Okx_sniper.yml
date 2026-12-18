name: OKX Sniper

on:
  schedule:
    - cron: '*/5 * * * *'
  workflow_dispatch:

permissions:
  contents: write

jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.10"

      - name: Install dependencies
        run: pip install requests

      - name: Run OKX Sniper
        env:
          BOT_TOKEN: ${{ secrets.BOT_TOKEN }}
          CHAT_ID: ${{ secrets.CHAT_ID }}
        run: python okx_sniper.py

      - name: Commit and Push Cache
        run: |
          git config --global user.name "GitHub Actions Bot"
          git config --global user.email "actions@github.com"
          if [ -f "okx_sniper_cache.json" ]; then
            git add okx_sniper_cache.json
            git commit -m "Update okx sniper cache [skip ci]" || echo "No changes to commit"
            git push
          else
            echo "ℹ️ لا يوجد ملف ذاكرة جديد لحفظه."
          fi
