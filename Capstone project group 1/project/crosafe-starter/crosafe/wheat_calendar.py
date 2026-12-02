"""Field planning windows using the FAO-56 Mediterranean winter wheat example."""
from datetime import timedelta


CALENDAR = (
    (-14, -1, ["Before sowing", "قبل الزراعة"],
     ["Choose a locally adapted variety and certified seed. Check seedbed moisture and set seeding rate with local extension.",
      "اختر صنفاً ملائماً محلياً وبذاراً معتمداً. افحص رطوبة مهد البذور وحدد معدل البذر مع الإرشاد الزراعي."],
     ["Test soil for nitrogen, phosphorus and potassium. Plan starter nutrients from the lab results and previous crop.",
      "حلل التربة للآزوت والفوسفور والبوتاسيوم. حدد احتياجات التسميد عند الزراعة وفق نتائج التحليل والمحصول السابق."],
     ["Check field history for weeds and disease. Choose a rust-resistant variety where available.",
      "راجع تاريخ الأعشاب والأمراض في الحقل واختر صنفاً مقاوماً للصدأ عند توفره."]),
    (0, 29, ["Sowing and establishment", "الزراعة والإنبات"],
     ["Verify seedbed moisture at sowing and inspect stand establishment after emergence.",
      "تحقق من رطوبة مهد البذور عند الزراعة وافحص كثافة النباتات بعد الإنبات."],
     ["At sowing, apply phosphorus or potassium only where the soil test calls for it. Include starter nitrogen only if recommended locally.",
      "عند الزراعة أضف الفوسفور أو البوتاسيوم إذا أوصى تحليل التربة بذلك، والآزوت التأسيسي وفق التوصية المحلية."],
     ["Scout poor emergence, seedling damage and early weeds.",
      "راقب ضعف الإنبات وأضرار البادرات والأعشاب المبكرة."]),
    (30, 169, ["Canopy development and tillering checks", "نمو الغطاء النباتي وفحص التفريع"],
     ["Check root-zone moisture as tillers develop. Increase checks as stem elongation approaches.",
      "افحص رطوبة منطقة الجذور أثناء التفريع وزد وتيرة الفحص مع اقتراب استطالة الساق."],
     ["At active tillering, review split nitrogen before jointing. Use stand density, moisture and the forecast to decide whether to top-dress.",
      "عند التفريع النشط راجع الدفعة الآزوتية قبل استطالة الساق. قيّم كثافة النباتات والرطوبة والتوقعات قبل الإضافة."],
     ["Check leaves for rust and watch for Sunn pest adults from early spring. Confirm a suspected outbreak locally.",
      "افحص الأوراق بحثاً عن الصدأ وراقب حشرات السونة البالغة بدءاً من أوائل الربيع. تحقق محلياً عند الاشتباه بإصابة."]),
    (170, 209, ["Mid-season and reproductive checks", "منتصف الموسم وفحوص المراحل التكاثرية"],
     ["Verify the actual stage. Prioritize moisture checks from stem elongation through booting and flowering.",
      "تحقق من مرحلة النمو الفعلية وأعط الأولوية لفحص الرطوبة من استطالة الساق حتى الانتفاخ والإزهار."],
     ["Review crop color and growth. Discuss suspected deficiency with extension before adding nutrients.",
      "راجع لون المحصول ونموه وناقش أي نقص مشتبه به مع الإرشاد قبل إضافة المغذيات."],
     ["Inspect upper leaves for rust and count Sunn pest adults and nymphs where present. Use local thresholds to decide whether action is warranted.",
      "افحص الأوراق العليا بحثاً عن الصدأ وعد حشرات السونة البالغة والحوريات عند وجودها. استخدم العتبات المحلية لاتخاذ القرار."]),
    (210, 239, ["Grain filling to harvest", "امتلاء الحبوب حتى الحصاد"],
     ["Check moisture during grain filling. Confirm maturity and grain moisture before harvest.",
      "افحص الرطوبة خلال امتلاء الحبوب وتحقق من النضج ورطوبة الحبوب قبل الحصاد."],
     ["Record nutrient applications and harvest yield to inform next season’s soil test and fertilizer plan.",
      "سجل كميات السماد والغلة لتوجيه تحليل التربة وخطة التسميد للموسم القادم."],
     ["Scout heads for Sunn pest damage and record affected areas.",
      "افحص السنابل لرصد أضرار السونة وسجل المناطق المصابة."]),
)

SEASON_DAYS = CALENDAR[-1][1] + 1
KC = {"initial_unfrozen": 0.70, "initial_frozen": 0.40, "mid": 1.15, "dry_harvest": 0.25}


def wheat_growth(planting_date, day):
    age = (day - planting_date).days
    title = ["Not yet planted", "لم يُزرع بعد"] if age < 0 else [
        "Past the estimated season", "بعد نهاية الموسم التقديري",
    ]
    for start, end, label, *_ in CALENDAR[1:]:
        if start <= age <= end:
            title = label
            break
    return {"title": title, "age_days": age, "season_days": SEASON_DAYS}


def wheat_kc(age):
    development, mid, late = (window[0] for window in CALENDAR[2:])
    initial, peak, end = KC["initial_unfrozen"], KC["mid"], KC["dry_harvest"]
    if 0 <= age < development:
        return initial
    if development <= age < mid:
        return initial + (peak - initial) * (age - development) / (mid - development)
    if mid <= age < late:
        return peak
    if late <= age < SEASON_DAYS:
        return peak + (end - peak) * (age - late) / (SEASON_DAYS - 1 - late)
    raise ValueError("Outside the estimated wheat season")


def wheat_calendar(day, irrigation):
    water_action = (
        ["For an irrigated field, use measured root-zone depletion and expected rain to decide when to irrigate.",
         "للحقل المروي، استخدم عجز رطوبة منطقة الجذور المقاس والأمطار المتوقعة لتحديد موعد الري."]
        if irrigation == "irrigated" else
        ["For a rain-fed field, use moisture checks to track stress and plan around rainfall.",
         "للحقل البعلي، استخدم فحوص الرطوبة لمتابعة الإجهاد والتخطيط وفق الأمطار."]
    )
    return {
        "water_action": water_action,
        "windows": [{
            "start": day + timedelta(days=start),
            "end": day + timedelta(days=end),
            "title": title, "fieldwork": fieldwork, "fertilizer": fertilizer, "scouting": scouting,
        } for start, end, title, fieldwork, fertilizer, scouting in CALENDAR],
    }
