"""6.1 / 6.2 text tools and layout: translations of every new string. Order: ar, fr, es, de, it, pt, tr, ru, hi, ur.
python tools/i18n/tr_v62.py merges them into steady/locales/*.json."""
import json
import os

LANGS = ["ar", "fr", "es", "de", "it", "pt", "tr", "ru", "hi", "ur"]
T = {
    "A box, a solid bar or an underline behind the words.": (
        "مربع أو شريط ملوّن أو خط سفلي خلف الكلمات.", "Un cadre, une barre pleine ou un soulignement derrière les mots.",
        "Una caja, una barra sólida o un subrayado detrás de las palabras.", "Ein Kasten, ein Balken oder eine Unterstreichung hinter den Wörtern.",
        "Un riquadro, una barra piena o una sottolineatura dietro le parole.", "Uma caixa, uma barra sólida ou um sublinhado atrás das palavras.",
        "Kelimelerin arkasında bir kutu, düz bir şerit veya alt çizgi.", "Плашка, сплошная полоса или подчёркивание за словами.",
        "शब्दों के पीछे एक बॉक्स, ठोस पट्टी या रेखांकन।", "الفاظ کے پیچھے ایک ڈبہ، ٹھوس پٹی یا خط کشیدہ۔"),
    "A line around every letter. 0 = no outline.": (
        "خط حول كل حرف. 0 = بدون حدّ.", "Un trait autour de chaque lettre. 0 = aucun contour.",
        "Una línea alrededor de cada letra. 0 = sin contorno.", "Eine Linie um jeden Buchstaben. 0 = keine Kontur.",
        "Una linea attorno a ogni lettera. 0 = nessun contorno.", "Uma linha em volta de cada letra. 0 = sem contorno.",
        "Her harfin çevresinde bir çizgi. 0 = kontur yok.", "Линия вокруг каждой буквы. 0 = без обводки.",
        "हर अक्षर के चारों ओर एक रेखा। 0 = कोई आउटलाइन नहीं।", "ہر حرف کے گرد ایک لکیر۔ 0 = کوئی خاکہ نہیں۔"),
    "A soft light around the letters in their own colour - neon signs, night titles.": (
        "ضوء ناعم حول الحروف بلونها - لافتات نيون وعناوين ليلية.", "Une lumière douce autour des lettres, dans leur couleur - néons, titres de nuit.",
        "Una luz suave alrededor de las letras, en su propio color: neones, títulos nocturnos.", "Ein weiches Licht um die Buchstaben in ihrer Farbe - Neonschilder, Nachttitel.",
        "Una luce morbida attorno alle lettere, nel loro colore: insegne al neon, titoli notturni.", "Uma luz suave em volta das letras, na própria cor - neon, títulos noturnos.",
        "Harflerin çevresinde kendi renginde yumuşak bir ışık - neon tabelalar, gece başlıkları.", "Мягкое свечение вокруг букв их же цветом - неоновые вывески, ночные титры.",
        "अक्षरों के चारों ओर उन्हीं के रंग की कोमल रोशनी - नियॉन साइन, रात के टाइटल।", "حروف کے گرد انہی کے رنگ کی نرم روشنی - نیون سائن، رات کے عنوانات۔"),
    "Alignment": ("المحاذاة", "Alignement", "Alineación", "Ausrichtung", "Allineamento", "Alinhamento", "Hizalama", "Выравнивание", "संरेखण", "سیدھ"),
    "All styles": ("كل الأنماط", "Tous les styles", "Todos los estilos", "Alle Stile", "Tutti gli stili", "Todos os estilos", "Tüm stiller", "Все стили", "सभी स्टाइल", "تمام اسٹائل"),
    "Fewer styles": ("أنماط أقل", "Moins de styles", "Menos estilos", "Weniger Stile", "Meno stili", "Menos estilos", "Daha az stil", "Меньше стилей", "कम स्टाइल", "کم اسٹائل"),
    "Background": ("الخلفية", "Arrière-plan", "Fondo", "Hintergrund", "Sfondo", "Fundo", "Arka plan", "Фон", "पृष्ठभूमि", "پس منظر"),
    "Black (font weight)": ("أسود عريض", "Black", "Black", "Black", "Black", "Black", "Black", "Сверхжирный", "ब्लैक", "بلیک"),
    "Light (font weight)": ("رفيع", "Léger", "Ligera", "Leicht", "Leggero", "Leve", "İnce", "Тонкий", "हल्का", "ہلکا"),
    "Regular (font weight)": ("عادي", "Normal", "Normal", "Normal", "Normale", "Normal", "Normal", "Обычный", "सामान्य", "عام"),
    "Medium (font weight)": ("متوسط", "Moyen", "Media", "Mittel", "Medio", "Médio", "Orta", "Средний", "मध्यम", "درمیانہ"),
    "Breaking": ("عاجل", "Flash info", "Última hora", "Eilmeldung", "Ultim'ora", "Urgente", "Son dakika", "Срочно", "ब्रेकिंग", "بریکنگ"),
    "Case": ("حالة الأحرف", "Casse", "Mayúsculas", "Schreibweise", "Maiuscole", "Maiúsculas", "Harf durumu", "Регистр", "केस", "حروف کی صورت"),
    "Centre": ("وسط", "Centre", "Centro", "Mitte", "Centro", "Centro", "Orta", "По центру", "मध्य", "درمیان"),
    "Left": ("يسار", "Gauche", "Izquierda", "Links", "Sinistra", "Esquerda", "Sol", "Слева", "बाएँ", "بائیں"),
    "Right": ("يمين", "Droite", "Derecha", "Rechts", "Destra", "Direita", "Sağ", "Справа", "दाएँ", "دائیں"),
    "Cinematic": ("سينمائي", "Cinéma", "Cinematográfico", "Kino", "Cinematografico", "Cinematográfico", "Sinematik", "Кино", "सिनेमैटिक", "سنیما"),
    "Clean": ("نظيف", "Épuré", "Limpio", "Klar", "Pulito", "Limpo", "Sade", "Чистый", "साफ़", "صاف"),
    "Click to see every font writing your text. Hover a font to preview it on the video; click to keep it. Fonts that have the letters of your language come first.": (
        "انقر لترى كل خط يكتب نصّك. مرّر فوق خط لمعاينته على الفيديو، وانقر لاعتماده. الخطوط التي تحوي حروف لغتك تظهر أولاً.",
        "Cliquez pour voir chaque police écrire votre texte. Survolez une police pour l'essayer sur la vidéo ; cliquez pour la garder. Les polices qui ont les lettres de votre langue passent en premier.",
        "Haz clic para ver cada fuente escribiendo tu texto. Pasa el cursor para probarla en el vídeo; haz clic para quedártela. Primero salen las fuentes con las letras de tu idioma.",
        "Klicken, um jede Schrift mit Ihrem Text zu sehen. Mit der Maus darüber zeigt sie sich im Video; Klick übernimmt sie. Schriften mit den Buchstaben Ihrer Sprache stehen vorn.",
        "Fai clic per vedere ogni font che scrive il tuo testo. Passaci sopra per provarlo sul video; clic per tenerlo. Prima i font con le lettere della tua lingua.",
        "Clique para ver cada fonte escrevendo o seu texto. Passe o cursor para testar no vídeo; clique para ficar com ela. As fontes com as letras do seu idioma aparecem primeiro.",
        "Metninizi her yazı tipiyle görmek için tıklayın. Videoda denemek için üzerine gelin; seçmek için tıklayın. Dilinizin harflerine sahip yazı tipleri önce gelir.",
        "Нажмите, чтобы увидеть свой текст каждым шрифтом. Наведите на шрифт - он появится на видео; нажмите, чтобы выбрать. Шрифты с буквами вашего языка идут первыми.",
        "हर फ़ॉन्ट में अपना टेक्स्ट देखने के लिए क्लिक करें। वीडियो पर आज़माने के लिए फ़ॉन्ट पर होवर करें; रखने के लिए क्लिक करें। आपकी भाषा के अक्षरों वाले फ़ॉन्ट पहले आते हैं।",
        "ہر فونٹ میں اپنا متن دیکھنے کے لیے کلک کریں۔ ویڈیو پر آزمانے کے لیے فونٹ پر ماؤس رکھیں؛ رکھنے کے لیے کلک کریں۔ آپ کی زبان کے حروف والے فونٹ پہلے آتے ہیں۔"),
    "Direction": ("الاتجاه", "Direction", "Dirección", "Richtung", "Direzione", "Direção", "Yön", "Направление", "दिशा", "سمت"),
    "Drag the title on the video to move it. Drag a corner to resize it, the round handle to turn it. Arrow keys nudge it; Shift moves it further.": (
        "اسحب العنوان على الفيديو لتحريكه، واسحب زاوية لتغيير حجمه، والمقبض الدائري لتدويره. الأسهم تحركه قليلاً، ومع Shift أكثر.",
        "Faites glisser le titre sur la vidéo pour le déplacer. Un coin le redimensionne, la poignée ronde le fait tourner. Les flèches le décalent ; Maj le déplace davantage.",
        "Arrastra el título sobre el vídeo para moverlo. Una esquina cambia su tamaño y el tirador redondo lo gira. Las flechas lo ajustan; con Mayús, más lejos.",
        "Titel im Video ziehen, um ihn zu verschieben. Eine Ecke ändert die Größe, der runde Griff dreht ihn. Pfeiltasten verschieben ihn leicht, mit Umschalt weiter.",
        "Trascina il titolo sul video per spostarlo. Un angolo lo ridimensiona, la maniglia tonda lo ruota. Le frecce lo spostano di poco; con Maiusc di più.",
        "Arraste o título no vídeo para o mover. Um canto redimensiona-o e a pega redonda roda-o. As setas ajustam-no; com Shift, mais longe.",
        "Taşımak için başlığı videoda sürükleyin. Köşe boyutunu değiştirir, yuvarlak tutamak döndürür. Ok tuşları biraz kaydırır; Shift ile daha fazla.",
        "Перетащите титр на видео, чтобы сдвинуть его. Угол меняет размер, круглая ручка - поворот. Стрелки сдвигают понемногу, с Shift - сильнее.",
        "टाइटल को खिसकाने के लिए वीडियो पर खींचें। कोना खींचकर आकार बदलें, गोल हैंडल से घुमाएँ। ऐरो कुंजियाँ थोड़ा खिसकाती हैं; Shift के साथ ज़्यादा।",
        "عنوان ہٹانے کے لیے ویڈیو پر کھینچیں۔ کونا کھینچ کر سائز بدلیں، گول ہینڈل سے گھمائیں۔ تیر کی کلیدیں تھوڑا سرکاتی ہیں؛ Shift کے ساتھ زیادہ۔"),
    "Editorial": ("تحريري", "Éditorial", "Editorial", "Editorial", "Editoriale", "Editorial", "Editoryal", "Журнальный", "एडिटोरियल", "اداریہ"),
    "Gold 3D": ("ذهبي ثلاثي الأبعاد", "Or 3D", "Oro 3D", "Gold 3D", "Oro 3D", "Ouro 3D", "Altın 3D", "Золото 3D", "गोल्ड 3D", "سنہری 3D"),
    "Gradient": ("تدرّج", "Dégradé", "Degradado", "Verlauf", "Sfumatura", "Gradiente", "Gradyan", "Градиент", "ग्रेडिएंट", "گریڈینٹ"),
    "Headline": ("عنوان رئيسي", "Gros titre", "Titular", "Schlagzeile", "Titolone", "Manchete", "Manşet", "Заголовок", "हेडलाइन", "سرخی"),
    "Italic": ("مائل", "Italique", "Cursiva", "Kursiv", "Corsivo", "Itálico", "İtalik", "Курсив", "इटैलिक", "ترچھا"),
    "Keep this look as one of your styles, for any title in any project.": (
        "احفظ هذا المظهر كأحد أنماطك، لأي عنوان في أي مشروع.", "Gardez ce rendu parmi vos styles, pour tout titre de tout projet.",
        "Guarda este aspecto entre tus estilos, para cualquier título en cualquier proyecto.", "Diesen Look als eigenen Stil behalten - für jeden Titel in jedem Projekt.",
        "Tieni questo aspetto tra i tuoi stili, per ogni titolo in ogni progetto.", "Guarde este visual nos seus estilos, para qualquer título em qualquer projeto.",
        "Bu görünümü stillerinizden biri olarak saklayın; her projede her başlık için.", "Сохраните этот вид в своих стилях - для любого титра в любом проекте.",
        "इस लुक को अपनी स्टाइल में रखें, किसी भी प्रोजेक्ट के किसी भी टाइटल के लिए।", "اس انداز کو اپنے اسٹائل میں رکھیں، کسی بھی پروجیکٹ کے کسی بھی عنوان کے لیے۔"),
    "Kufi": ("كوفي", "Coufique", "Cúfico", "Kufi", "Cufico", "Cúfico", "Kufi", "Куфи", "कूफ़ी", "کوفی"),
    "Layout": ("التخطيط", "Mise en page", "Diseño", "Layout", "Layout", "Layout", "Yerleşim", "Макет", "लेआउट", "ترتیب"),
    "Letter spacing": ("تباعد الأحرف", "Interlettrage", "Espaciado", "Laufweite", "Spaziatura", "Espaçamento", "Harf aralığı", "Межбуквенный интервал", "अक्षर अंतर", "حروف کا فاصلہ"),
    "Line height": ("ارتفاع السطر", "Interligne", "Interlineado", "Zeilenhöhe", "Interlinea", "Altura da linha", "Satır yüksekliği", "Межстрочный интервал", "पंक्ति ऊँचाई", "سطر کی اونچائی"),
    "Lower third": ("شريط سفلي", "Bandeau bas", "Rótulo inferior", "Bauchbinde", "Sottopancia", "Terço inferior", "Alt bant", "Нижняя плашка", "लोअर थर्ड", "زیریں پٹی"),
    "Name": ("الاسم", "Nom", "Nombre", "Name", "Nome", "Nome", "Ad", "Название", "नाम", "نام"),
    "Opacity": ("العتامة", "Opacité", "Opacidad", "Deckkraft", "Opacità", "Opacidade", "Opaklık", "Непрозрачность", "अपारदर्शिता", "دھندلاپن"),
    "Outline": ("حدّ", "Contour", "Contorno", "Kontur", "Contorno", "Contorno", "Kontur", "Обводка", "आउटलाइन", "خاکہ"),
    "Padding": ("الهامش الداخلي", "Marge", "Margen", "Innenabstand", "Margine", "Margem", "Dolgu", "Отступ", "पैडिंग", "اندرونی فاصلہ"),
    "Place the title on something that moves - a car, a face, a sign - at any moment, then pin it: Steady tracks that spot for as long as the title is on screen and the title moves with it.": (
        "ضع العنوان على شيء يتحرك - سيارة أو وجه أو لافتة - في أي لحظة ثم ثبّته: يتتبّع Steady تلك النقطة طوال ظهور العنوان ويتحرك العنوان معها.",
        "Placez le titre sur quelque chose qui bouge - une voiture, un visage, un panneau - puis épinglez-le : Steady suit ce point tant que le titre est à l'écran.",
        "Coloca el título sobre algo que se mueva (un coche, una cara, un cartel) y fíjalo: Steady sigue ese punto mientras el título esté en pantalla.",
        "Setzen Sie den Titel auf etwas, das sich bewegt - ein Auto, ein Gesicht, ein Schild - und heften Sie ihn an: Steady verfolgt den Punkt, solange der Titel zu sehen ist.",
        "Metti il titolo su qualcosa che si muove - un'auto, un volto, un'insegna - e fissalo: Steady segue quel punto finché il titolo è sullo schermo.",
        "Coloque o título sobre algo que se mexe - um carro, um rosto, uma placa - e fixe-o: o Steady segue esse ponto enquanto o título estiver no ecrã.",
        "Başlığı hareket eden bir şeyin üzerine koyun - bir araba, bir yüz, bir tabela - ve sabitleyin: Steady başlık ekrandayken o noktayı izler.",
        "Поставьте титр на что-то движущееся - машину, лицо, вывеску - и закрепите: Steady отслеживает эту точку, пока титр на экране.",
        "टाइटल को किसी चलती चीज़ पर रखें - कार, चेहरा, साइन - और पिन करें: जब तक टाइटल स्क्रीन पर है, Steady उस जगह को ट्रैक करता है।",
        "عنوان کو کسی حرکت کرتی چیز پر رکھیں - گاڑی، چہرہ، سائن - اور پن کریں: جب تک عنوان اسکرین پر ہے، Steady اس جگہ کو ٹریک کرتا ہے۔"),
    "Poster": ("ملصق", "Affiche", "Póster", "Plakat", "Poster", "Cartaz", "Afiş", "Постер", "पोस्टर", "پوسٹر"),
    "Remove this style": ("احذف هذا النمط", "Supprimer ce style", "Quitar este estilo", "Diesen Stil entfernen", "Rimuovi questo stile", "Remover este estilo", "Bu stili kaldır", "Удалить этот стиль", "यह स्टाइल हटाएँ", "یہ اسٹائل ہٹائیں"),
    "Retro 3D": ("ريترو ثلاثي الأبعاد", "Rétro 3D", "Retro 3D", "Retro 3D", "Retrò 3D", "Retro 3D", "Retro 3D", "Ретро 3D", "रेट्रो 3D", "ریٹرو 3D"),
    "Rotation": ("الدوران", "Rotation", "Rotación", "Drehung", "Rotazione", "Rotação", "Döndürme", "Поворот", "घुमाव", "گردش"),
    "Roundness": ("استدارة الزوايا", "Arrondi", "Redondez", "Rundung", "Arrotondamento", "Arredondamento", "Yuvarlaklık", "Скругление", "गोलाई", "گولائی"),
    "Save style": ("احفظ النمط", "Enregistrer le style", "Guardar estilo", "Stil speichern", "Salva stile", "Guardar estilo", "Stili kaydet", "Сохранить стиль", "स्टाइल सेव करें", "اسٹائل محفوظ کریں"),
    "Second colour": ("اللون الثاني", "Seconde couleur", "Segundo color", "Zweite Farbe", "Secondo colore", "Segunda cor", "İkinci renk", "Второй цвет", "दूसरा रंग", "دوسرا رنگ"),
    "Shadow colour": ("لون الظل", "Couleur de l'ombre", "Color de la sombra", "Schattenfarbe", "Colore dell'ombra", "Cor da sombra", "Gölge rengi", "Цвет тени", "छाया का रंग", "سائے کا رنگ"),
    "Signature": ("توقيع", "Signature", "Firma", "Signatur", "Firma", "Assinatura", "İmza", "Подпись", "सिग्नेचर", "دستخط"),
    "Styles": ("الأنماط", "Styles", "Estilos", "Stile", "Stili", "Estilos", "Stiller", "Стили", "स्टाइल", "اسٹائل"),
    "Subtitle": ("ترجمة سفلية", "Sous-titre", "Subtítulo", "Untertitel", "Sottotitolo", "Legenda", "Altyazı", "Субтитр", "सबटाइटल", "ذیلی سرخی"),
    "Tag": ("وسم", "Étiquette", "Etiqueta", "Etikett", "Etichetta", "Etiqueta", "Etiket", "Метка", "टैग", "ٹیگ"),
    "Type your title. Enter starts a new line.": (
        "اكتب عنوانك. Enter يبدأ سطراً جديداً.", "Tapez votre titre. Entrée commence une nouvelle ligne.",
        "Escribe tu título. Intro empieza una línea nueva.", "Titel eingeben. Eingabe beginnt eine neue Zeile.",
        "Scrivi il titolo. Invio inizia una nuova riga.", "Escreva o título. Enter começa uma nova linha.",
        "Başlığınızı yazın. Enter yeni satır başlatır.", "Введите титр. Enter начинает новую строку.",
        "अपना टाइटल लिखें। Enter नई पंक्ति शुरू करता है।", "اپنا عنوان لکھیں۔ Enter نئی سطر شروع کرتا ہے۔"),
    "Underline": ("خط سفلي", "Soulignement", "Subrayado", "Unterstrichen", "Sottolineato", "Sublinhado", "Alt çizgi", "Подчёркивание", "रेखांकन", "خط کشیدہ"),
    "Weight": ("السُمك", "Graisse", "Grosor", "Stärke", "Peso", "Peso", "Kalınlık", "Начертание", "मोटाई", "موٹائی"),
    "Neon": ("نيون", "Néon", "Neón", "Neon", "Neon", "Néon", "Neon", "Неон", "नियॉन", "نیون"),
    "Steady {}. Free, and it works offline.": (
        "ستيدي {}. مجاني ويعمل دون إنترنت.", "Steady {}. Gratuit, et fonctionne hors ligne.", "Steady {}. Gratis y funciona sin conexión.",
        "Steady {}. Kostenlos und offline nutzbar.", "Steady {}. Gratuito e funziona offline.", "Steady {}. Grátis e funciona offline.",
        "Steady {}. Ücretsiz ve çevrimdışı çalışır.", "Steady {}. Бесплатно и работает без интернета.",
        "Steady {}. मुफ़्त, और ऑफ़लाइन चलता है।", "Steady {}۔ مفت، اور آف لائن چلتا ہے۔"),
}

# Merged during the 6.2 pass (also already in the locales). "Light" and "Black" mean light and the colour;
# the font weights have their own keys ("Light (font weight)" ...).
EXTRA = {
    "Help buttons": ("أزرار المساعدة", "Boutons d'aide", "Botones de ayuda", "Hilfe-Knöpfe", "Pulsanti di aiuto", "Botões de ajuda", "Yardım düğmeleri", "Кнопки подсказок", "सहायता बटन", "مدد کے بٹن"),
    "Use on all titles": ("طبّق على كل العناوين", "Appliquer à tous les titres", "Usar en todos los títulos", "Für alle Titel", "Usa su tutti i titoli", "Usar em todos os títulos", "Tüm başlıklara uygula", "Применить ко всем титрам", "सभी टाइटल पर लगाएँ", "تمام عنوانات پر لگائیں"),
    "Every title now has this look.": ("كل العناوين الآن بهذا المظهر.", "Tous les titres ont maintenant ce rendu.", "Todos los títulos tienen ahora este aspecto.", "Alle Titel haben jetzt diesen Look.", "Ora tutti i titoli hanno questo aspetto.", "Todos os títulos têm agora este visual.", "Artık tüm başlıklar bu görünümde.", "Теперь все титры выглядят так.", "अब सभी टाइटल इसी लुक में हैं।", "اب تمام عنوانات اسی انداز میں ہیں۔"),
    "Your title": ("عنوانك", "Votre titre", "Tu título", "Ihr Titel", "Il tuo titolo", "O seu título", "Başlığınız", "Ваш титр", "आपका टाइटल", "آپ کا عنوان"),
    "points followed": ("نقطة متتبَّعة", "points suivis", "puntos seguidos", "Punkte verfolgt", "punti seguiti", "pontos seguidos", "nokta izleniyor", "точек отслеживается", "बिंदु ट्रैक हो रहे", "نقطے ٹریک ہو رہے"),
    "ignored, moving on their own": ("متجاهَلة، تتحرك وحدها", "ignorés, ils bougent seuls", "ignorados, se mueven solos", "ignoriert, bewegen sich selbst", "ignorati, si muovono da soli", "ignorados, se movem sozinhos", "yok sayıldı, kendi hareket ediyor", "игнорируется, движутся сами", "नज़रअंदाज़, अपने आप हिल रहे", "نظرانداز، خود حرکت کر رہے"),
    "SURE": ("ثقة", "SÛR", "SEGURO", "SICHER", "SICURO", "CERTEZA", "EMİN", "УВЕРЕННОСТЬ", "भरोसा", "یقین"),
    "FRAME": ("إطار", "IMAGE", "FOTOGRAMA", "BILD", "FOTOGRAMMA", "FOTOGRAMA", "KARE", "КАДР", "फ़्रेम", "فریم"),
    "built-in (ONNX)": ("المحرك المدمج (ONNX)", "le moteur intégré (ONNX)", "el motor integrado (ONNX)", "der eingebauten Engine (ONNX)", "il motore integrato (ONNX)", "o motor integrado (ONNX)", "yerleşik motorda (ONNX)", "встроенном движке (ONNX)", "बिल्ट-इन इंजन (ONNX)", "بلٹ اِن انجن (ONNX)"),
    "Log folder": ("مجلد السجلات", "Dossier des journaux", "Carpeta de registros", "Protokollordner", "Cartella dei log", "Pasta de registos", "Günlük klasörü", "Папка журналов", "लॉग फ़ोल्डर", "لاگ فولڈر"),
    "Light": ("الضوء", "Lumière", "Luz", "Licht", "Luce", "Luz", "Işık", "Свет", "रोशनी", "روشنی"),
    "Black": ("أسود", "Noir", "Negro", "Schwarz", "Nero", "Preto", "Siyah", "Чёрный", "काला", "سیاہ"),
    "Title style": ("نمط العنوان", "Style de titre", "Estilo de título", "Titelstil", "Stile titolo", "Estilo de título", "Başlık stili", "Стиль титра", "टाइटल स्टाइल", "عنوان کا اسٹائل"),
    "Title designer": ("مصمّم العناوين", "Création de titres", "Diseñador de títulos", "Titel-Designer", "Designer di titoli", "Designer de títulos", "Başlık tasarımcısı", "Дизайнер титров", "टाइटल डिज़ाइनर", "عنوان ڈیزائنر"),
    "16 styles, outline, glow, drag it on the video": ("16 نمطاً، حدود، توهّج، واسحبه على الفيديو", "16 styles, contour, lueur, à glisser sur la vidéo", "16 estilos, contorno, brillo, arrástralo sobre el vídeo", "16 Stile, Kontur, Glühen, direkt im Video ziehen", "16 stili, contorno, bagliore, trascinalo sul video", "16 estilos, contorno, brilho, arraste no vídeo", "16 stil, kontur, parıltı, videoda sürükle", "16 стилей, контур, свечение, двигайте прямо на видео", "16 स्टाइल, आउटलाइन, ग्लो, वीडियो पर ही खींचें", "16 اسٹائل، آؤٹ لائن، چمک، ویڈیو پر ہی کھینچیں"),
}
T.update(EXTRA)

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    loc = os.path.join(here, "..", "..", "steady", "locales")
    for i, code in enumerate(LANGS):
        p = os.path.join(loc, code + ".json")
        d = json.load(open(p, encoding="utf-8"))
        for k, v in T.items():
            assert len(v) == 10, k
            assert v[i].count("{}") == k.count("{}"), (code, k)
            d[k] = v[i]
        json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("merged", len(T), "strings into", len(LANGS), "languages")
