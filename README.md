# BIST Real-Return Engine V3

Long-horizon, monthly-rebalanced BIST portfolio whose objective is to beat Turkish CPI over 12 months (secondary: XU100). Free data only, runs on GitHub Actions. See **README_TR.md**.

- Daily run after close: `python main.py`
- Walk-forward research backtest: `python backtest_optimizer.py`
- Weekly audit / self-test: `python longterm_auditor.py`, `python main.py --self-test`
- Dashboard: `streamlit run app.py`

## Araştırma Kapsamı ve Kontrol Alanı

- Durum JSON'u → `short_history_research.assets`: tüm mevcut snapshot varlıkları, 5/21/63/126/252 seans momentum ve ters mantık için bağımsız, ileri tarihli 21 seanslık işaretsel gözlemler. Eksik mumlar tamamlanmış sayılmaz.
- Normal 260 seans, likidite ve 30 hisselik kesit koşulu işlem/portföy için kalır. Araştırma için fazladan 20 varlık dönüşümlü sorgulanır; bunların verisi emir hesabına girmez. Kayıtlar brüt düzeltilmiş fiyat gözlemi, yürütülebilir PnL değil.


## Araştırma kapsamı — ortak Superlab kontrolü

- [Native research Actions](../../actions/workflows/native_strategy_research.yml): `research_scope.json` teknik, temel/olay, hesaplama, yön, işlem, sentez, bağımsız doğrulama ve kapasite boyutlarını ayırır. `IMPLEMENTATION_PRESENT_NOT_TEST_PROOF` gerçek test sonucu değildir.
- Yerel veri yalnız kendi repo iş akışında; tek gerçek kaynak, sınırlı iş paketleri, mevcut guardian arşivi. PAPER ve LIVE onayından bağımsız.
- BIST: 600 fiyat-hesaplama/sentez/yön/vade hücresi/varlık; 5/21/63 seans gerçek kapanış referansları ve iki maliyet. Bit maskesi ile tek kaynak girdisi. Bu ek hat portföyün reel getiri eşiği ve emirlerini değiştirmez.

### Eaverse kaynak kurtarma yöntemi

Mevcut sınırlı toplu Yahoo yeniden sorgusu yeterli ortak işlem kesitini oluşturamazsa, seçilmiş eksik hisselerin en fazla sekizi aynı Yahoo düzeltilmiş günlük seri ile tekil sorgulanır. Tam son seans, OHLCV, tarih sırası ve önceki örtüşen değerler doğrulanır; çelişki veya eksik kanıt eski seriyi değiştirmez. Veri kapsamı raporu tekil kurtarma sonucunu ayrıca gösterir. Portföy seçimi, eşikler ve normal veri yoluna dokunulmaz.
