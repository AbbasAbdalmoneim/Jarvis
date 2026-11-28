# J.A.R.V.I.S — مساعدك الصوتي على الويندوز

<p align="center"><img src="docs/hud_preview.gif" width="560" alt="Jarvis HUD"></p>

بتناديه بكلمة واحدة، بيطلع ليك أنيميشن على الشاشة زي حق أفلام آيرون مان، وبيسمع كلامك بالسوداني أو الإنجليزي، وبيفهمه بمخ ذكاء اصطناعي، وبيرد عليك بصوت، وبينفذ الأوامر في الجهاز.

---

## ١. البيعمله جارفيس

- بتقول ليهو "جارفيس" وبيصحى
  `Wake word: "Jarvis"`
- أو بتصفّق مرتين ورا بعض 👏👏
  `Double clap`
- أو بتضغط اختصار الكيبورد
  `Ctrl + Alt + J`
- لمن تناديه بيرد عليك بصوت جارفيس الإنجليزي
  `"Yes, sir?"`
- لمن تغيّر السماعة أو المايك في الويندوز، جارفيس بيتحوّل معاك براه
  `Follows the default audio device`
- وضع الألعاب: أول ما تفتح لعبة، جارفيس بيفضّي كرت الشاشة عشان الفريمات ما تقع، وما بيطلع أنيميشن ولا أصوات فوق اللعبة (بس صوته لمن يرد)
  `Game mode`
- ذاكرة دائمة: تقول ليهو "اتذكر إنو امتحاني يوم ١٥"، وبعد أسبوع لو سألتو بيعرف
  `Long-term memory`
- روتينات: جملة واحدة تعمل كذا حاجة، زي "وضع اللعب" أو "وضع الشغل"، وممكن تعمل روتين جديد بصوتك
  `Routines`
- الديسكورد جوه اللعبة: يقفل المايك أو يطرشك أو يطلعك من الروم
  `Discord control`
- إحصائياتك في فالو: الرانك وآخر ماتش
  `VALORANT stats`
- يحفظ آخر لقطة من اللعب
  `Clip (NVIDIA Instant Replay)`
- يفتح مشروعك في VS Code ويشغّل السيرفرات
  `Project launcher`
- بيفتح ويقفل البرامج
  `open_app / close_app`
- بيتحكم في الصوت والأغاني (تشغيل، إيقاف، الجاية، السابقة)
  `volume / media`
- بيتحكم في إضاءة شاشة اللابتوب
  `brightness`
- بيقول ليك حالة الجهاز: البطارية، المعالج، الرام، حرارة كرت الشاشة
  `system_status`
- الطقس في أي مدينة
  `weather`
- بيبحث في جوجل، بيشغّل فيديو في يوتيوب، بيبحث في سبوتيفاي
  `browse`
- بيجيب أخبار ومعلومات حديثة من النت
  `web_search`
- منبّه وتذكيرات ("ذكرني بعد ربع ساعة")
  `timer`
- بيشوف شاشتك ويشرح ليك الفيها (مثلاً رسالة خطأ)
  `look_at_screen`
- لقطة شاشة، فتح المجلدات، قفل الجهاز، إطفاء وإعادة تشغيل (بعد ما يتأكد منك)
  `screenshot / open_folder / power`

---

## ٢. المتطلبات

- ويندوز ١٠ أو ١١
  `Windows 10 / 11`
- بايثون نسخة ٣.١٢ (مفضلة)
  `Python 3.12`
- مايك وسماعات
- إنترنت (للمخ وللصوت)
- اشتراك Claude Pro (نفس اشتراكك العادي، من غير أي دفع زيادة)
  `Claude Pro / Max`
- كرت شاشة إنفيديا اختياري، بيخلي فهم الكلام أسرع بكتير
  `NVIDIA GPU (optional)`

---

## ٣. التثبيت خطوة بخطوة

**الخطوة ١ — ثبّت بايثون**
نزّله من الرابط ده، وأثناء التثبيت علّم على الخيار ده:
```
https://www.python.org/downloads/
☑ Add python.exe to PATH
```

**الخطوة ٢ — نزّل المشروع من GitHub**
افتح صفحة المشروع، واضغط الزرار الأخضر، وبعدها نزّل الملف المضغوط:
```
https://github.com/AbbasAbdalmoneim/Jarvis
Code  →  Download ZIP
```
أو لو عندك Git:
```
git clone https://github.com/AbbasAbdalmoneim/Jarvis.git
```
فك الضغط في مكان ثابت، مثلاً مجلد المستندات (ما تخليه في التنزيلات عشان ما يتمسح بالغلط).

**الخطوة ٣ — شغّل ملف التثبيت**
جوه المجلد، اضغط دبل كليك على:
```
setup.bat
```
لو الويندوز طلّع رسالة حماية زرقاء، اضغط:
```
More info  →  Run anyway
```
الملف ده بيعمل كل حاجة براه: بيثبت المكتبات، وبعدها بيفتح المتصفح عشان تسجّل دخول بحساب Claude بتاعك (نفس حساب الـ Pro)، وفي الآخر بيعمل فحص كامل (المايك، السماعات، كرت الشاشة، الصوت، والاتصال بـ Claude).
لو داير تسجّل دخول تاني في أي وقت:
```
login.bat
```
أول مرة بينزّل نماذج فهم الكلام، فممكن ياخد شوية وقت (حوالي ١.٧ جيجا مع كرت الشاشة).

**الخطوة ٤ — شغّل جارفيس**
```
run.bat
```
بيظهر أيقونة صغيرة جنب الساعة تحت، وبيسلّم عليك. خلاص، ناديه.

---

### صوت عربي زي البني آدم (Gemini)

الصوت العربي العادي ممكن يطلع زي الروبوت. عشان يبقى طبيعي زي صوت Gemini:
1. شغّل الملف ده
   ```
   gemini_key.bat
   ```
2. بتفتح ليك صفحة Google AI Studio. سجّل دخول بحساب Google، واضغط Create API key
   `Free Gemini API key`
3. انسخ المفتاح والصقه في الشاشة السوداء، واسمع الأصوات واختار البيعجبك

الخدمة مجانية في حدود معيّنة. لو الحد خلص، جارفيس بيرجع للصوت القديم كم دقيقة وبعدها يرجع لـ Gemini براه.
`Free tier, automatic fallback`

---

## ٤. طريقة الاستخدام

قول "جارفيس" وبعدها الأمر طوالي في نفس الجملة، أو قول "جارفيس" بس واستنى الأنيميشن يطلع وبعدها اتكلم.
بعد ما يرد عليك، بيفضل سامعك كم ثانية، فممكن تكمّل الكلام من غير ما تناديه تاني.

أمثلة بالسوداني:
```
جارفيس افتح كروم
جارفيس علّي الصوت لسبعين
جارفيس شغّل لي أغنية محمد وردي في يوتيوب
جارفيس الطقس شنو هسي؟
جارفيس ذكرني بعد عشرين دقيقة أشيل الأكل من النار
جارفيس البطارية كم؟
جارفيس شوف الشاشة دي وقول لي الغلط وين
جارفيس اقفل ديسكورد
جارفيس اقفل الجهاز
جارفيس اتذكر إنو امتحان قواعد البيانات يوم ١٥ ديسمبر
جارفيس امتحاني متين؟
جارفيس وضع اللعب
جارفيس اعمل روتين اسمو السهر: افتح سبوتيفاي ونزّل الصوت لتلاتين
جارفيس اقفل المايك في الديسكورد
جارفيس رانكي كم؟
جارفيس كيف كانت آخر ماتش؟
جارفيس سجّل دي
جارفيس شغّل مشروع الشات
خلاص شكراً
```

الروتينات الجاهزة:
- وضع اللعب: يفتح ديسكورد وفالو
  `gaming`
- وضع الشغل: يفتح VS Code وكروم وسبوتيفاي
  `work`
- وضع المذاكرة: يقفل ديسكورد ويشغّل موسيقى مذاكرة
  `study`
- تصبح على خير: يوقف الموسيقى وينزّل الصوت
  `goodnight`

ملاحظات:
- إحصائيات فالو بتشتغل لمن برنامج رايوت أو فالو يكون فاتح.
  `Riot Client must be running`
- اللقطة محتاجة تفعّل Instant Replay في برنامج NVIDIA مرة واحدة (اضغط Alt+Z، بعدها Instant Replay، بعدها شغّلو).
  `NVIDIA Instant Replay`
- الذاكرة والروتينات محفوظة في مجلد data جوه مجلد جارفيس، وما بترفع على GitHub.
  `data/`

أمثلة بالإنجليزي:
```
Jarvis, open Valorant
Jarvis, what's my GPU temperature?
Jarvis, next song
Jarvis, what's the latest news about the Champions League?
```

عشان تقاطعه وهو بيتكلم، أضغط الاختصار:
```
Ctrl + Alt + J
```

من الأيقونة الجنب الساعة ممكن:
- توقف الاستماع لكلمة "جارفيس" مؤقتاً
  `Pause wake word`
- تفتح ملف السجل لو في مشكلة
  `Open logs folder`
- تقفل البرنامج
  `Quit`

عشان تشوف الأنيميشن براه من غير مايك ولا ذكاء اصطناعي:
```
demo.bat
```

عشان يشتغل براه مع الويندوز:
```
add_to_startup.bat
```

---

## ٥. الإعدادات

كل الإعدادات في الملف ده جوه المجلد (افتحه بالمفكرة):
```
.env
```

- طريقة تشغيل المخ: باشتراكك (الافتراضي)، أو بمفتاح API مدفوع بالاستخدام (أسرع شوية)
  ```
  JARVIS_BRAIN=pro
  JARVIS_BRAIN=api
  ANTHROPIC_API_KEY=sk-ant-...
  ```

- المخ: الأسرع والأرخص، أو الأذكى والأبطأ شوية
  ```
  JARVIS_MODEL=claude-haiku-5-5
  JARVIS_MODEL=claude-sonnet-5-5
  ```
- الاسم البيناديك بيه، ومدينتك للطقس
  ```
  JARVIS_USER_NAME=Boss
  JARVIS_CITY=Cairo
  ```
- الصوت العربي: شغّل الملف ده، بيسمّعك كل الأصوات العربية بنفس الجملة السودانية، واختار الأعجبك بالرقم. جارفيس بيتحدّث براه
  ```
  voices.bat
  ```
- الرد لمن تناديه (افصل بين الخيارات بالعلامة دي |)
  ```
  JARVIS_ACK=Yes, sir?|At your service, sir.
  ```
- وضع الألعاب: لو داير الأنيميشن والأصوات تظهر فوق الألعاب برضو
  ```
  JARVIS_GAME_HUD=true
  JARVIS_GAME_SOUNDS=true
  ```
- التصفيق: كبّر الرقم لو ما بيلقط تصفيقك، أو وقّفه خالص
  ```
  JARVIS_CLAP_SENSITIVITY=1.5
  JARVIS_CLAP=false
  ```
- لون الأنيميشن وحجمه ومكانه
  ```
  JARVIS_HUD_COLOR=#3DF5FF
  JARVIS_HUD_SCALE=1.0
  JARVIS_HUD_POSITION=center
  ```
- حساسية المايك: كبّرها لو ما بيسمعك، صغّرها لو بيصحى من الإزعاج
  ```
  JARVIS_MIC_SENSITIVITY=1.0
  ```
- البحث في النت (بيكلف زيادة شوية، وقّفه لو ما محتاجه)
  ```
  JARVIS_WEB_SEARCH=false
  ```

- اختصارات الديسكورد (لو غيّرتها في الديسكورد). عشان "اطلعني من الروم" يشتغل، أضف اختصار لـ Disconnect في الديسكورد وكتبو هنا
  ```
  JARVIS_DISCORD_MUTE_KEY=ctrl+shift+m
  JARVIS_DISCORD_DEAFEN_KEY=ctrl+shift+d
  JARVIS_DISCORD_DISCONNECT_KEY=ctrl+shift+f9
  ```
- اللقطات: NVIDIA أو Xbox Game Bar
  ```
  JARVIS_CLIP_APP=nvidia
  ```
- مجلدات زيادة فيها مشاريعك (لو جارفيس ما لقاها براه)
  ```
  JARVIS_PROJECT_DIRS=D:\Code;E:\Work
  ```

بعد أي تعديل واحفظ الملف، جارفيس بيعيد تشغيل نفسه براه في ثواني.

---

## ٦. التكلفة

- باشتراك Pro: ما في أي دفع زيادة. الاستخدام بينحسب من حدود اشتراكك، ونفس الحدود دي مشتركة مع تطبيق Claude العادي. أوامر جارفيس صغيرة، فما بتاكل كتير
  `JARVIS_BRAIN=pro`
- لو اخترت مفتاح API بدل الاشتراك: الأمر الواحد حوالي عُشر سنت، والبحث في النت سنت للبحث الواحد
  `JARVIS_BRAIN=api`
- فهم الكلام شغال في جهازك، مجاني
  `faster-whisper`
- الصوت مجاني
  `edge-tts`

---

## ٧. الخصوصية

- صوتك ما بيطلع من جهازك؛ فهم الكلام بيحصل جوه الجهاز
- النص بس هو البيمشي لـ Claude عشان يفهمه
- نص الرد بيمشي لخدمة مايكروسوفت عشان يتحول لصوت
- لقطات الشاشة ما بتمشي لأي مكان إلا لمن تطلب منه يشوف شاشتك

---

## ٨. مشاكل وحلول

**ما بيسمعني لمن أناديه**
شغّل نسخة الكونسول وشوف هو سامع شنو:
```
run_debug.bat
```
لو ما في كلام ظاهر، كبّر حساسية المايك، أو اختار المايك الصاح من إعدادات الصوت في الويندوز.
وقول الاسم واضح في أول الجملة.

**بيصحى براه من غير ما أناديه**
صغّر الحساسية:
```
JARVIS_MIC_SENSITIVITY=0.7
```
ولو التصفيق هو السبب (مثلاً الكتابة على الكيبورد قريب من المايك):
```
JARVIS_CLAP_SENSITIVITY=0.7
```

**فهم الكلام بطيء**
شوف في الفحص هل شغال على كرت الشاشة ولا المعالج:
```
.venv\Scripts\python.exe check.py
```
لو كاتب المعالج وعندك كرت إنفيديا: حدّث تعريف الكرت، وشغّل ملف التثبيت تاني.
`setup.bat`

**الأنيميشن ما ظاهر فوق اللعبة**
خلي اللعبة على وضع الشاشة الكاملة بدون حواف:
```
Windowed Fullscreen / Borderless
```

**بيقول ما مسجّل دخول**
شغّل الملف ده وسجّل دخول بحساب الـ Pro:
```
login.bat
```

**بيقول وصلت حد الاستخدام**
ده حد اشتراك Pro (كل خمس ساعات)، وبيتجدد براه. نفس الحد مشترك مع تطبيق Claude.

**بيقول المفتاح غلط (في وضع الـ API بس)**
افتح الملف وتأكد إنه السطر ده فيه مفتاحك كامل بدون مسافات:
```
ANTHROPIC_API_KEY=sk-ant-...
```

**صوت ويندوز آلي بدل الصوت الحلو**
ده معناه مافي نت، أو خدمة مايكروسوفت واقفة مؤقتاً. بيرجع براه.

**الاختصار ما شغال**
ممكن برنامج تاني ماسكه. غيّره:
```
JARVIS_HOTKEY=ctrl+alt+k
```

---

## ٩. هيكل المشروع

```
main.py              نقطة البداية: الأنيميشن، الأيقونة، الاختصار
config.py            كل الإعدادات
check.py             فحص شامل للجهاز
jarvis/
  assistant.py       المايسترو: صحيان، تسجيل، سؤال، رد، متابعة
  overlay.py         أنيميشن الـ HUD
  audio.py           المايك، السماعات، كشف الكلام، المؤثرات الصوتية
  stt.py             تحويل الصوت لنص (Whisper)
  tts.py             تحويل النص لصوت
  brain_pro.py       التواصل مع Claude باشتراكك (Agent SDK)
  brain.py           التواصل مع Claude بمفتاح API
  login.py           تسجيل الدخول بحساب Claude
  tools.py           مهارات الجهاز
  textutil.py        كشف كلمة جارفيس وتقطيع الجمل
  hotkey.py          اختصار الكيبورد
  voices.py          اختيار الصوت العربي
  gemini_key.py      تفعيل صوت Gemini
  games.py           كشف الألعاب (وضع الألعاب)
  memory.py          الذاكرة الدائمة
  projects.py        كشف المشاريع وتشغيلها
  valorant.py        إحصائيات فالو
  keys.py            إرسال اختصارات الكيبورد (ديسكورد واللقطات)
```

---

## English (quick start)

A Jarvis-style voice assistant for Windows: say **"Jarvis"** (or double-clap, or press `Ctrl+Alt+J`), an Iron-Man HUD animates on screen, and it answers in Sudanese Arabic or English using Claude, while controlling your PC (apps, volume, media, weather, web search, timers, screenshots, reading your screen, long-term memory, routines, Discord mute/deafen, VALORANT rank and match stats, NVIDIA Instant Replay clips, and launching your code projects).

1. Install **Python 3.12** (tick *Add python.exe to PATH*).
2. Download this repo (**Code → Download ZIP**) and extract it somewhere permanent.
3. Double-click **`setup.bat`**: installs everything, downloads the speech models, runs a self-check, then opens a browser to sign in with your **Claude Pro/Max** account (or set `JARVIS_BRAIN=api` in `.env` to use an API key instead).
4. Jarvis starts automatically. Later, use **`run.bat`**; **`add_to_startup.bat`** starts it with Windows.

Speech recognition runs locally with faster-whisper (NVIDIA GPU recommended), voices come from Microsoft Edge neural TTS, and the brain is Claude through the Claude Agent SDK.
