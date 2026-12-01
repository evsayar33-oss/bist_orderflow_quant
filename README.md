# BIST Real-Return Engine V3

Long-horizon, monthly-rebalanced BIST portfolio whose objective is to beat Turkish CPI over 12 months (secondary: XU100). Free data only, runs on GitHub Actions. See **README_TR.md**.

- Daily run after close: `python main.py`
- Walk-forward research backtest: `python backtest_optimizer.py`
- Weekly audit / self-test: `python longterm_auditor.py`, `python main.py --self-test`
- Dashboard: `streamlit run app.py`

## Araştırma Kapsamı ve Kontrol Alanı

- Durum JSON'u → `short_history_research.assets`: tüm mevcut snapshot varlıkları, 5/21/63/126/252 seans momentum ve ters mantık için bağımsız, ileri tarihli 21 seanslık işaretsel gözlemler. Eksik mumlar tamamlanmış sayılmaz.
- Normal 260 seans, likidite ve 30 hisselik kesit koşulu işlem/portföy için kalır. Araştırma için fazladan 20 varlık dönüşümlü sorgulanır; bunların verisi emir hesabına girmez. Kayıtlar brüt düzeltilmiş fiyat gözlemi, yürütülebilir PnL değil.
