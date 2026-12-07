"""Beta 1.0 (3) fixes: plain-language errors, the heal brush size, safer downloads. Order: ar, fr, es, de, it, pt, tr, ru, hi, ur."""
import json
import os

LANGS = ["ar", "fr", "es", "de", "it", "pt", "tr", "ru", "hi", "ur"]
T = {
    "Steady could not reach the internet to download this. Check the connection and try again.": (
        "تعذّر على Steady الوصول إلى الإنترنت لتنزيل هذا. تحقّق من الاتصال وحاول مرة أخرى.",
        "Steady n'a pas pu accéder à Internet pour télécharger ceci. Vérifiez la connexion et réessayez.",
        "Steady no pudo conectarse a Internet para descargar esto. Revisa la conexión e inténtalo de nuevo.",
        "Steady konnte das Internet nicht erreichen, um dies herunterzuladen. Prüfen Sie die Verbindung und versuchen Sie es erneut.",
        "Steady non è riuscito a raggiungere Internet per scaricarlo. Controlla la connessione e riprova.",
        "O Steady não conseguiu aceder à Internet para transferir isto. Verifique a ligação e tente novamente.",
        "Steady bunu indirmek için internete ulaşamadı. Bağlantıyı kontrol edip yeniden dene.",
        "Steady не удалось подключиться к интернету, чтобы это скачать. Проверьте подключение и попробуйте ещё раз.",
        "Steady इसे डाउनलोड करने के लिए इंटरनेट तक नहीं पहुँच सका। कनेक्शन जाँचें और फिर से कोशिश करें।",
        "Steady اسے ڈاؤن لوڈ کرنے کے لیے انٹرنیٹ تک نہیں پہنچ سکا۔ کنکشن چیک کریں اور دوبارہ کوشش کریں۔"),
    "The disk is full. Free some space and try again.": (
        "القرص ممتلئ. أفرغ بعض المساحة وحاول مرة أخرى.",
        "Le disque est plein. Libérez de l'espace et réessayez.",
        "El disco está lleno. Libera espacio e inténtalo de nuevo.",
        "Der Datenträger ist voll. Geben Sie Speicherplatz frei und versuchen Sie es erneut.",
        "Il disco è pieno. Libera un po' di spazio e riprova.",
        "O disco está cheio. Liberte algum espaço e tente novamente.",
        "Disk dolu. Biraz yer açıp yeniden dene.",
        "Диск заполнен. Освободите место и попробуйте ещё раз.",
        "डिस्क भर गई है। कुछ जगह खाली करें और फिर से कोशिश करें।",
        "ڈسک بھر گئی ہے۔ کچھ جگہ خالی کریں اور دوبارہ کوشش کریں۔"),
    "This computer ran out of memory. Close other programs, or try a shorter clip or a smaller photo.": (
        "نفدت ذاكرة هذا الجهاز. أغلق البرامج الأخرى، أو جرّب مقطعًا أقصر أو صورة أصغر.",
        "Cet ordinateur manque de mémoire. Fermez d'autres programmes, ou essayez un clip plus court ou une photo plus petite.",
        "Este ordenador se quedó sin memoria. Cierra otros programas o prueba con un clip más corto o una foto más pequeña.",
        "Diesem Computer ist der Arbeitsspeicher ausgegangen. Schließen Sie andere Programme oder versuchen Sie einen kürzeren Clip oder ein kleineres Foto.",
        "Questo computer ha esaurito la memoria. Chiudi altri programmi o prova una clip più corta o una foto più piccola.",
        "Este computador ficou sem memória. Feche outros programas, ou experimente um clip mais curto ou uma foto mais pequena.",
        "Bu bilgisayarın belleği yetmedi. Diğer programları kapat ya da daha kısa bir klip veya daha küçük bir fotoğraf dene.",
        "На этом компьютере закончилась память. Закройте другие программы или попробуйте клип покороче или фото поменьше.",
        "इस कंप्यूटर की मेमोरी कम पड़ गई। दूसरे प्रोग्राम बंद करें, या छोटी क्लिप या छोटी फ़ोटो आज़माएँ।",
        "اس کمپیوٹر کی میموری کم پڑ گئی۔ دوسرے پروگرام بند کریں، یا چھوٹی کلپ یا چھوٹی تصویر آزمائیں۔"),
    "Steady is not allowed to write there. Choose another folder and try again.": (
        "لا يُسمح لـ Steady بالكتابة هناك. اختر مجلدًا آخر وحاول مرة أخرى.",
        "Steady n'a pas le droit d'écrire à cet endroit. Choisissez un autre dossier et réessayez.",
        "Steady no tiene permiso para escribir ahí. Elige otra carpeta e inténtalo de nuevo.",
        "Steady darf dort nicht schreiben. Wählen Sie einen anderen Ordner und versuchen Sie es erneut.",
        "Steady non può scrivere lì. Scegli un'altra cartella e riprova.",
        "O Steady não tem permissão para escrever aí. Escolha outra pasta e tente novamente.",
        "Steady'nin oraya yazma izni yok. Başka bir klasör seçip yeniden dene.",
        "Steady не может сохранять туда. Выберите другую папку и попробуйте ещё раз.",
        "Steady को वहाँ लिखने की अनुमति नहीं है। कोई दूसरा फ़ोल्डर चुनें और फिर से कोशिश करें।",
        "Steady کو وہاں لکھنے کی اجازت نہیں ہے۔ کوئی دوسرا فولڈر چنیں اور دوبارہ کوشش کریں۔"),
    "A file Steady needs is missing. It may have been moved, renamed or deleted.": (
        "ملف يحتاجه Steady مفقود. ربما نُقل أو أُعيدت تسميته أو حُذف.",
        "Un fichier dont Steady a besoin est introuvable. Il a peut-être été déplacé, renommé ou supprimé.",
        "Falta un archivo que Steady necesita. Puede que se haya movido, renombrado o eliminado.",
        "Eine Datei, die Steady braucht, fehlt. Sie wurde vielleicht verschoben, umbenannt oder gelöscht.",
        "Manca un file che serve a Steady. Potrebbe essere stato spostato, rinominato o eliminato.",
        "Falta um ficheiro de que o Steady precisa. Pode ter sido movido, renomeado ou eliminado.",
        "Steady'nin ihtiyaç duyduğu bir dosya eksik. Taşınmış, yeniden adlandırılmış ya da silinmiş olabilir.",
        "Не хватает файла, который нужен Steady. Возможно, его переместили, переименовали или удалили.",
        "Steady को जिस फ़ाइल की ज़रूरत है वह नहीं मिली। शायद उसे हटाया गया, नाम बदला गया या मिटा दिया गया।",
        "Steady کو جس فائل کی ضرورت ہے وہ موجود نہیں۔ شاید اسے منتقل کیا گیا، نام بدلا گیا یا حذف کر دیا گیا۔"),
    "Steady could not read or write this media file. It may be damaged, or in a format Steady can't open.": (
        "تعذّر على Steady قراءة ملف الوسائط هذا أو كتابته. ربما يكون تالفًا أو بصيغة لا يفتحها Steady.",
        "Steady n'a pas pu lire ou écrire ce fichier média. Il est peut-être endommagé, ou dans un format que Steady ne sait pas ouvrir.",
        "Steady no pudo leer ni escribir este archivo. Puede estar dañado o en un formato que Steady no abre.",
        "Steady konnte diese Mediendatei nicht lesen oder schreiben. Sie ist vielleicht beschädigt oder in einem Format, das Steady nicht öffnen kann.",
        "Steady non è riuscito a leggere o scrivere questo file. Potrebbe essere danneggiato o in un formato che Steady non apre.",
        "O Steady não conseguiu ler ou escrever este ficheiro. Pode estar danificado ou num formato que o Steady não abre.",
        "Steady bu medya dosyasını okuyamadı ya da yazamadı. Dosya bozuk olabilir ya da Steady'nin açamadığı bir biçimde olabilir.",
        "Steady не удалось прочитать или записать этот файл. Возможно, он повреждён или в формате, который Steady не открывает.",
        "Steady इस मीडिया फ़ाइल को पढ़ या लिख नहीं सका। शायद यह खराब है, या ऐसे फ़ॉर्मेट में है जिसे Steady नहीं खोल सकता।",
        "Steady اس میڈیا فائل کو پڑھ یا لکھ نہیں سکا۔ شاید یہ خراب ہے، یا ایسے فارمیٹ میں ہے جسے Steady نہیں کھول سکتا۔"),
    "The download was not complete. Try again.": (
        "لم يكتمل التنزيل. حاول مرة أخرى.", "Le téléchargement n'est pas complet. Réessayez.",
        "La descarga no se completó. Inténtalo de nuevo.", "Der Download ist unvollständig. Versuchen Sie es erneut.",
        "Il download non è completo. Riprova.", "A transferência não ficou completa. Tente novamente.",
        "İndirme tamamlanmadı. Yeniden dene.", "Загрузка не завершилась. Попробуйте ещё раз.",
        "डाउनलोड पूरा नहीं हुआ। फिर से कोशिश करें।", "ڈاؤن لوڈ مکمل نہیں ہوا۔ دوبارہ کوشش کریں۔"),
    "This clip has no sound to turn into words.": (
        "لا يحتوي هذا المقطع على صوت لتحويله إلى كلمات.", "Ce clip n'a pas de son à transformer en mots.",
        "Este clip no tiene sonido que convertir en palabras.", "Dieser Clip hat keinen Ton, der in Worte umgewandelt werden kann.",
        "Questa clip non ha audio da trasformare in parole.", "Este clip não tem som para transformar em palavras.",
        "Bu klipte sözlere dönüştürülecek ses yok.", "В этом клипе нет звука, который можно превратить в слова.",
        "इस क्लिप में शब्दों में बदलने के लिए कोई आवाज़ नहीं है।", "اس کلپ میں الفاظ میں بدلنے کے لیے کوئی آواز نہیں ہے۔"),
    "The AI tool could not run on this computer. Please send a report so it can be fixed.": (
        "تعذّر تشغيل أداة الذكاء الاصطناعي على هذا الجهاز. يُرجى إرسال بلاغ لإصلاحها.",
        "L'outil d'IA n'a pas pu fonctionner sur cet ordinateur. Envoyez un signalement pour qu'il soit corrigé.",
        "La herramienta de IA no pudo funcionar en este ordenador. Envía un informe para que se pueda arreglar.",
        "Das KI-Werkzeug konnte auf diesem Computer nicht laufen. Bitte senden Sie einen Bericht, damit es behoben werden kann.",
        "Lo strumento IA non è riuscito a funzionare su questo computer. Invia una segnalazione così si può correggere.",
        "A ferramenta de IA não conseguiu funcionar neste computador. Envie um relatório para que possa ser corrigida.",
        "Yapay zekâ aracı bu bilgisayarda çalışamadı. Düzeltilebilmesi için lütfen bir rapor gönder.",
        "Инструмент ИИ не смог запуститься на этом компьютере. Отправьте отчёт, чтобы это исправили.",
        "AI टूल इस कंप्यूटर पर नहीं चल सका। कृपया रिपोर्ट भेजें ताकि इसे ठीक किया जा सके।",
        "AI ٹول اس کمپیوٹر پر نہیں چل سکا۔ براہ کرم رپورٹ بھیجیں تاکہ اسے ٹھیک کیا جا سکے۔"),
    "Something went wrong. Your project is safe. Please send a report so it can be fixed.": (
        "حدث خطأ ما. مشروعك آمن. يُرجى إرسال بلاغ لإصلاحه.",
        "Un problème est survenu. Votre projet est intact. Envoyez un signalement pour qu'il soit corrigé.",
        "Algo salió mal. Tu proyecto está a salvo. Envía un informe para que se pueda arreglar.",
        "Etwas ist schiefgelaufen. Ihr Projekt ist sicher. Bitte senden Sie einen Bericht, damit es behoben werden kann.",
        "Qualcosa è andato storto. Il tuo progetto è al sicuro. Invia una segnalazione così si può correggere.",
        "Algo correu mal. O seu projeto está seguro. Envie um relatório para que possa ser corrigido.",
        "Bir şeyler ters gitti. Projen güvende. Düzeltilebilmesi için lütfen bir rapor gönder.",
        "Что-то пошло не так. Ваш проект в сохранности. Отправьте отчёт, чтобы это исправили.",
        "कुछ गड़बड़ हो गई। आपका प्रोजेक्ट सुरक्षित है। कृपया रिपोर्ट भेजें ताकि इसे ठीक किया जा सके।",
        "کچھ غلط ہو گیا۔ آپ کا پروجیکٹ محفوظ ہے۔ براہ کرم رپورٹ بھیجیں تاکہ اسے ٹھیک کیا جا سکے۔"),
    "STOPPED": ("توقّف", "ARRÊTÉ", "DETENIDO", "ANGEHALTEN", "INTERROTTO", "PARADO", "DURDU", "ОСТАНОВЛЕНО",
                "रुक गया", "رک گیا"),
    "How big the heal brush is. The [ and ] keys change it too.": (
        "حجم فرشاة المعالجة. يغيّره المفتاحان [ و ] أيضًا.",
        "La taille du pinceau correcteur. Les touches [ et ] la changent aussi.",
        "El tamaño del pincel corrector. Las teclas [ y ] también lo cambian.",
        "Wie groß der Reparaturpinsel ist. Die Tasten [ und ] ändern sie auch.",
        "Quanto è grande il pennello correttivo. Anche i tasti [ e ] la cambiano.",
        "O tamanho do pincel de correção. As teclas [ e ] também o mudam.",
        "Onarım fırçasının boyutu. [ ve ] tuşları da değiştirir.",
        "Размер восстанавливающей кисти. Клавиши [ и ] тоже его меняют.",
        "हील ब्रश कितना बड़ा है। [ और ] कुंजियाँ भी इसे बदलती हैं।",
        "ہیل برش کتنا بڑا ہے۔ [ اور ] کیز بھی اسے بدلتی ہیں۔"),
    "Smaller / bigger heal brush": (
        "فرشاة معالجة أصغر / أكبر", "Pinceau correcteur plus petit / plus grand", "Pincel corrector más pequeño / más grande",
        "Reparaturpinsel kleiner / größer", "Pennello correttivo più piccolo / più grande", "Pincel de correção menor / maior",
        "Onarım fırçası küçük / büyük", "Кисть меньше / больше", "हील ब्रश छोटा / बड़ा", "ہیل برش چھوٹا / بڑا"),
    "This download has no checksum to check it against, so Steady did not use it.": (
        "لا يوجد لهذا التنزيل رمز تحقق للمقارنة، لذلك لم يستخدمه Steady.",
        "Ce téléchargement n'a pas de somme de contrôle pour le vérifier, Steady ne l'a donc pas utilisé.",
        "Esta descarga no tiene suma de comprobación para verificarla, así que Steady no la usó.",
        "Für diesen Download gibt es keine Prüfsumme, darum hat Steady ihn nicht verwendet.",
        "Questo download non ha un checksum per verificarlo, quindi Steady non l'ha usato.",
        "Esta transferência não tem soma de verificação para a confirmar, por isso o Steady não a usou.",
        "Bu indirmenin karşılaştırılacak bir sağlama toplamı yok, bu yüzden Steady onu kullanmadı.",
        "У этой загрузки нет контрольной суммы для проверки, поэтому Steady её не использовал.",
        "इस डाउनलोड को जाँचने के लिए कोई चेकसम नहीं है, इसलिए Steady ने इसका इस्तेमाल नहीं किया।",
        "اس ڈاؤن لوڈ کو جانچنے کے لیے کوئی چیک سم نہیں، اس لیے Steady نے اسے استعمال نہیں کیا۔"),
    "This update has no checksum to check it against, so Steady did not use it.": (
        "لا يوجد لهذا التحديث رمز تحقق للمقارنة، لذلك لم يستخدمه Steady.",
        "Cette mise à jour n'a pas de somme de contrôle pour la vérifier, Steady ne l'a donc pas utilisée.",
        "Esta actualización no tiene suma de comprobación para verificarla, así que Steady no la usó.",
        "Für dieses Update gibt es keine Prüfsumme, darum hat Steady es nicht verwendet.",
        "Questo aggiornamento non ha un checksum per verificarlo, quindi Steady non l'ha usato.",
        "Esta atualização não tem soma de verificação para a confirmar, por isso o Steady não a usou.",
        "Bu güncellemenin karşılaştırılacak bir sağlama toplamı yok, bu yüzden Steady onu kullanmadı.",
        "У этого обновления нет контрольной суммы для проверки, поэтому Steady его не использовал.",
        "इस अपडेट को जाँचने के लिए कोई चेकसम नहीं है, इसलिए Steady ने इसका इस्तेमाल नहीं किया।",
        "اس اپ ڈیٹ کو جانچنے کے لیے کوئی چیک سم نہیں، اس لیے Steady نے اسے استعمال نہیں کیا۔"),
    "Steady refused a download address that is not secure.": (
        "رفض Steady عنوان تنزيل غير آمن.", "Steady a refusé une adresse de téléchargement non sécurisée.",
        "Steady rechazó una dirección de descarga que no es segura.", "Steady hat eine unsichere Download-Adresse abgelehnt.",
        "Steady ha rifiutato un indirizzo di download non sicuro.", "O Steady recusou um endereço de transferência que não é seguro.",
        "Steady güvenli olmayan bir indirme adresini reddetti.", "Steady отклонил небезопасный адрес загрузки.",
        "Steady ने एक असुरक्षित डाउनलोड पता अस्वीकार कर दिया।", "Steady نے ایک غیر محفوظ ڈاؤن لوڈ پتہ مسترد کر دیا۔"),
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
