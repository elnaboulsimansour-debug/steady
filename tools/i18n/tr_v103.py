"""Beta 1.0 (3): automatic updates. Order: ar, fr, es, de, it, pt, tr, ru, hi, ur."""
import json
import os

LANGS = ["ar", "fr", "es", "de", "it", "pt", "tr", "ru", "hi", "ur"]
T = {
    "Update automatically": ("التحديث تلقائيًا", "Mettre à jour automatiquement", "Actualizar automáticamente", "Automatisch aktualisieren",
                             "Aggiorna automaticamente", "Atualizar automaticamente", "Otomatik güncelle", "Обновлять автоматически",
                             "अपने-आप अपडेट करें", "خودکار اپ ڈیٹ کریں"),
    "Each time Steady opens (and every few hours) it asks GitHub for a newer version - one small request, nothing about you is sent - and installs it by itself. It restarts on its own only when nothing is open; otherwise the new version is there next time. Off: you choose when.": (
        "في كل مرة يُفتح فيها Steady (وكل بضع ساعات) يسأل GitHub عن إصدار أحدث - طلب صغير واحد ولا يُرسل شيء عنك - ويثبّته بنفسه. لا يعيد التشغيل وحده إلا إذا لم يكن هناك شيء مفتوح؛ وإلا فستجد الإصدار الجديد في المرة القادمة. عند الإيقاف: تختار أنت الوقت.",
        "À chaque ouverture (et toutes les quelques heures), Steady demande à GitHub s'il existe une version plus récente - une petite requête, rien sur vous n'est envoyé - et l'installe tout seul. Il ne redémarre de lui-même que si rien n'est ouvert ; sinon, la nouvelle version sera là la prochaine fois. Désactivé : vous choisissez quand.",
        "Cada vez que se abre Steady (y cada pocas horas) pregunta a GitHub si hay una versión nueva - una petición pequeña, no se envía nada sobre ti - y la instala sola. Solo se reinicia por sí mismo si no hay nada abierto; si no, la nueva versión estará la próxima vez. Desactivado: tú eliges cuándo.",
        "Bei jedem Start (und alle paar Stunden) fragt Steady bei GitHub nach einer neueren Version - eine kleine Anfrage, nichts über Sie wird gesendet - und installiert sie selbst. Es startet nur von allein neu, wenn nichts geöffnet ist; sonst ist die neue Version beim nächsten Mal da. Aus: Sie entscheiden, wann.",
        "A ogni apertura (e ogni poche ore) Steady chiede a GitHub se c'è una versione più recente - una piccola richiesta, nulla su di te viene inviato - e la installa da solo. Si riavvia da solo solo se non c'è nulla aperto; altrimenti la nuova versione ci sarà la prossima volta. Spento: scegli tu quando.",
        "Sempre que o Steady abre (e a cada poucas horas) pergunta ao GitHub se há uma versão mais recente - um pedido pequeno, nada sobre si é enviado - e instala-a sozinho. Só reinicia sozinho quando nada está aberto; caso contrário, a nova versão estará lá da próxima vez. Desligado: escolhe quando.",
        "Steady her açıldığında (ve birkaç saatte bir) GitHub'a daha yeni bir sürüm olup olmadığını sorar - küçük bir istek, seninle ilgili hiçbir şey gönderilmez - ve kendisi kurar. Yalnızca hiçbir şey açık değilken kendiliğinden yeniden başlar; aksi halde yeni sürüm bir sonraki açılışta hazırdır. Kapalı: ne zaman olacağını sen seçersin.",
        "При каждом запуске (и раз в несколько часов) Steady спрашивает GitHub о новой версии - один маленький запрос, о вас ничего не отправляется - и устанавливает её сам. Сам перезапускается, только когда ничего не открыто; иначе новая версия будет при следующем запуске. Выкл.: вы решаете когда.",
        "हर बार Steady खुलने पर (और हर कुछ घंटों में) यह GitHub से नए संस्करण के बारे में पूछता है - एक छोटा अनुरोध, आपके बारे में कुछ नहीं भेजा जाता - और खुद इंस्टॉल कर देता है। यह खुद तभी दोबारा शुरू होता है जब कुछ खुला न हो; वरना नया संस्करण अगली बार मिलेगा। बंद: आप तय करें कब।",
        "ہر بار Steady کھلنے پر (اور ہر چند گھنٹوں میں) یہ GitHub سے نئے ورژن کا پوچھتا ہے - ایک چھوٹی درخواست، آپ کے بارے میں کچھ نہیں بھیجا جاتا - اور خود انسٹال کر دیتا ہے۔ یہ خود تبھی دوبارہ شروع ہوتا ہے جب کچھ کھلا نہ ہو؛ ورنہ نیا ورژن اگلی بار ملے گا۔ بند: آپ طے کریں کب۔"),
    "is installed. Restart now, or it opens next time you start Steady.": (
        "مثبّت. أعد التشغيل الآن، أو سيُفتح في المرة القادمة التي تشغّل فيها Steady.", "est installé. Redémarrez maintenant, ou il s'ouvrira au prochain lancement de Steady.",
        "está instalado. Reinicia ahora o se abrirá la próxima vez que inicies Steady.", "ist installiert. Jetzt neu starten, oder es öffnet sich beim nächsten Start von Steady.",
        "è installato. Riavvia ora, o si aprirà al prossimo avvio di Steady.", "está instalado. Reinicie agora, ou abre da próxima vez que iniciar o Steady.",
        "kuruldu. Şimdi yeniden başlat ya da Steady'yi bir sonraki açışında açılsın.", "установлена. Перезапустите сейчас, или она откроется при следующем запуске Steady.",
        "इंस्टॉल हो गया। अभी दोबारा शुरू करें, या अगली बार Steady खोलने पर यह खुलेगा।", "انسٹال ہو گیا۔ ابھی دوبارہ شروع کریں، یا اگلی بار Steady کھولنے پر یہ کھلے گا۔"),
    "is installed - restarting in": ("مثبّت - إعادة التشغيل خلال", "est installé - redémarrage dans", "está instalado - se reinicia en",
                                     "ist installiert - Neustart in", "è installato - riavvio tra", "está instalado - reinicia em",
                                     "kuruldu - yeniden başlıyor:", "установлена - перезапуск через", "इंस्टॉल हो गया - दोबारा शुरू हो रहा है",
                                     "انسٹال ہو گیا - دوبارہ شروع ہو رہا ہے"),
    "is downloaded. Install it now? Steady closes and opens again.": (
        "تم تنزيله. هل تثبّته الآن؟ سيُغلق Steady ثم يُفتح من جديد.", "est téléchargé. L'installer maintenant ? Steady se ferme puis se rouvre.",
        "está descargado. ¿Instalarlo ahora? Steady se cierra y se vuelve a abrir.", "ist heruntergeladen. Jetzt installieren? Steady schließt sich und öffnet sich wieder.",
        "è scaricato. Installarlo ora? Steady si chiude e si riapre.", "está transferido. Instalar agora? O Steady fecha e volta a abrir.",
        "indirildi. Şimdi kurulsun mu? Steady kapanıp yeniden açılır.", "скачана. Установить сейчас? Steady закроется и откроется снова.",
        "डाउनलोड हो गया। अभी इंस्टॉल करें? Steady बंद होकर फिर खुलेगा।", "ڈاؤن لوڈ ہو گیا۔ ابھی انسٹال کریں؟ Steady بند ہو کر پھر کھلے گا۔"),
    "Install now": ("ثبّت الآن", "Installer maintenant", "Instalar ahora", "Jetzt installieren", "Installa ora", "Instalar agora", "Şimdi kur",
                    "Установить сейчас", "अभी इंस्टॉल करें", "ابھی انسٹال کریں"),
    "Updates by themselves": ("تحديثات تلقائية", "Mises à jour automatiques", "Actualizaciones automáticas", "Updates von allein",
                              "Aggiornamenti automatici", "Atualizações automáticas", "Kendiliğinden güncellemeler",
                              "Автоматические обновления", "अपने-आप अपडेट", "خود بخود اپ ڈیٹ"),
    "New versions install on their own. Steady restarts only when nothing is open.": (
        "تُثبَّت الإصدارات الجديدة تلقائيًا. لا يعيد Steady التشغيل إلا عندما لا يكون شيء مفتوحًا.",
        "Les nouvelles versions s'installent toutes seules. Steady ne redémarre que si rien n'est ouvert.",
        "Las versiones nuevas se instalan solas. Steady solo se reinicia si no hay nada abierto.",
        "Neue Versionen installieren sich selbst. Steady startet nur neu, wenn nichts geöffnet ist.",
        "Le nuove versioni si installano da sole. Steady si riavvia solo se non c'è nulla aperto.",
        "As novas versões instalam-se sozinhas. O Steady só reinicia quando nada está aberto.",
        "Yeni sürümler kendiliğinden kurulur. Steady yalnızca hiçbir şey açık değilken yeniden başlar.",
        "Новые версии устанавливаются сами. Steady перезапускается, только когда ничего не открыто.",
        "नए वर्ज़न अपने-आप इंस्टॉल हो जाते हैं। Steady तभी दोबारा शुरू होता है जब कुछ खुला न हो।",
        "نئے ورژن خود بخود انسٹال ہو جاتے ہیں۔ Steady تبھی دوبارہ شروع ہوتا ہے جب کچھ کھلا نہ ہو۔"),
}


def merge():
    loc = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "steady", "locales")
    for i, code in enumerate(LANGS):
        p = os.path.join(loc, code + ".json")
        d = json.load(open(p, encoding="utf-8"))
        for k, v in T.items():
            assert len(v) == 10, k
            d[k] = v[i]
        json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("merged", len(T))


if __name__ == "__main__":
    merge()
