# BIST kısa geçmiş bağımsız ileri araştırması

[Actions çalışması](https://github.com/evsayar33-oss/bist_orderflow_quant/actions/workflows/bist_short_history_forward.yml) ve
[ayrı araştırma kaydı](https://github.com/evsayar33-oss/bist_orderflow_quant/tree/research/bist-short-history-forward/research_state/short_history)
portföyün aylık incelemesine veya yeniden dengeleme durumuna bağlı değildir.

Gerçek aynı gün kapanışı yoksa yeni sinyal kaydedilmez. Her seans en çok 16
varlık tek Yahoo ayarlanmış günlük fiyat grubu ile sorgulanır. Bekleyen
vadeleri çözmek için yer ayrılır; kalan yerler en uzun süredir denenmeyen
isimlere döner. Evren son beş kayıtlı BIST listesinin birleşimidir; tek eksik liste eski isimleri kuyruktan atmaz. Bu evren
eksiksiz güncel/pit üyeliği kanıtı değildir; veri tarihi rapordadır.
Sonraki uygun seanslarda 5/21/63/126/252 kapanış momentumları ve tersleri
temel araştırma kurallarını aynen kullanır. Eksik/eskimiş sağlayıcı kapanışı
bekleyen kaydı silmez ve geçmiş gözlemi uydurmaz. Geçerli gözlem sonrasında
önceki giriş/çıkış referans fiyatı hâlâ yoksa eksik sonuç olarak sayılır.

Günlük özet planlanan, kayıtlı, bekleyen ve referans sonucu olan hücreleri
ayırır. Kullanılan değerler brüt ayarlanmış kapanış işaretleridir; masraflı
backtest, yürütülebilir fill, PAPER/LIVE kabulü, emir veya kârlılık kanıtı
değildir. Ham fiyatlar veya üretim portföyü tekrarlanmaz.
