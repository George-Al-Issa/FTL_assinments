import {api, appendRow, writeOptions} from "./common.js";
import {tr, eventLabel, today} from "./language.js";

const byId = id => document.getElementById(id);
const fieldForm = byId("farm-field");
const report = byId("farm-report");
const options = byId("crop-options");
const status = byId("report-status");
const weatherStatus = byId("weather-status");
let catalog, savedFields = [], currentField, latest, pendingField, pendingPlanting;
let reportVersion = 0;
let fieldVersion = 0;
const fieldContent = byId("field-content");
const fieldStatus = byId("field-status");
const advisorForm = byId("field-advisor");
const advisorStatus = byId("advisor-status");
const advisorResult = byId("advisor-result");
const advisorButton = advisorForm.querySelector("button");
let advice;

const map = window.L ? L.map("farm-map").setView([35, 38.25], 6) : null;
const pin = map ? L.marker([35, 38.25]) : null;
function setPin(latitude, longitude, zoom = false) {
    fieldForm.elements.latitude.value = latitude.toFixed(6);
    fieldForm.elements.longitude.value = longitude.toFixed(6);
    if (pin) pin.setLatLng([latitude, longitude]).addTo(map);
    if (map && zoom) map.setView([latitude, longitude], 16);
    byId("pin-status").textContent = tr("Location selected.", "تم تحديد الموقع.");
}
if (map) {
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    map.on("click", event => setPin(event.latlng.lat, event.latlng.lng));
    document.addEventListener("crosafe:view", event => {
        if (event.detail === "fields") requestAnimationFrame(() => map.invalidateSize());
    });
}
byId("use-location").addEventListener("click", () => {
    const unavailable = () => {
        byId("pin-status").textContent = tr("Could not get your location. Tap your field on the map.",
            "تعذّر الحصول على موقعك. اضغط على حقلك على الخريطة.");
    };
    if (!navigator.geolocation) return unavailable();
    navigator.geolocation.getCurrentPosition(
        ({coords}) => setPin(coords.latitude, coords.longitude, true), unavailable, {timeout: 10000},
    );
});

function fieldSummary(field) {
    const region = catalog.regions.find(item => item.id === field.region);
    const area = new Intl.NumberFormat(document.documentElement.lang, {maximumFractionDigits: 3});
    const water = field.irrigation === "irrigated" ? tr("Irrigated", "مروي") : tr("Rain-fed", "بعلي");
    return [region ? tr(region.en, region.ar) : field.region,
        `${area.format(field.area_ha * 10)} ${tr("dunams", "دونم")} (${area.format(field.area_ha)} ${tr("ha", "هكتار")})`, water].join(" · ");
}

function renderFields() {
    const list = byId("field-list");
    list.replaceChildren();
    byId("field-list-status").textContent = savedFields.length ? "" : tr("Add your first field below.", "أضف حقلك الأول أدناه.");
    for (const field of savedFields) {
        const row = document.createElement("li");
        const link = document.createElement("a");
        link.href = "#field/" + field.id;
        link.textContent = field.name;
        row.append(link);
        paragraph(row, fieldSummary(field));
        list.append(row);
    }
}

async function initialize() {
    try {
        [catalog, savedFields] = await Promise.all([
            api("/v1/planning/catalog"), api("/v1/planning/fields"),
        ]);
        renderFields();
    } catch (error) {
        byId("field-list-status").textContent = error.message;
        fieldStatus.textContent = error.message;
    }
}

fieldForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = fieldForm.querySelector('[type="submit"]');
    const {name, irrigation, area, unit, latitude, longitude} = Object.fromEntries(new FormData(fieldForm));
    const data = {name, irrigation, latitude: Number(latitude), longitude: Number(longitude),
        area_ha: Number(area) / (unit === "dunam" ? 10 : 1)};
    if (!latitude.trim() || !longitude.trim() || !Number.isFinite(data.latitude) || !Number.isFinite(data.longitude)
        || Math.abs(data.latitude) > 90 || Math.abs(data.longitude) > 180) {
        byId("farm-status").textContent = tr("Choose a valid field location on the map.", "حدد موقعاً صالحاً للحقل على الخريطة.");
        return;
    }
    if (data.area_ha < 0.001 || data.area_ha > 100000) {
        byId("farm-status").textContent = tr("Enter an area between 0.01 and 1,000,000 dunams.", "أدخل مساحة بين ٠٫٠١ ومليون دونم.");
        return;
    }
    button.disabled = true;
    const fingerprint = JSON.stringify(data);
    if (pendingField?.fingerprint !== fingerprint) pendingField = {fingerprint, id: crypto.randomUUID()};
    try {
        const saved = await api("/v1/planning/fields", writeOptions({...data, id: pendingField.id}));
        pendingField = undefined;
        if (!savedFields.some(field => field.id === saved.id)) savedFields.push(saved);
        if (!catalog) catalog = await api("/v1/planning/catalog");
        renderFields();
        fieldForm.reset();
        pin?.remove();
        byId("pin-status").textContent = "";
        byId("farm-status").textContent = tr("Field saved.", "تم حفظ الحقل.");
        location.hash = "field/" + saved.id;
    } catch (error) {
        byId("farm-status").textContent = error.message;
    } finally {
        button.disabled = false;
    }
});

function cropLabel(code) {
    const crop = catalog.crops[code];
    return crop ? tr(crop.en, crop.ar) : code;
}

function paragraph(parent, value) {
    const p = document.createElement("p");
    p.textContent = value;
    parent.append(p);
}

function renderField() {
    const field = currentField;
    byId("field-title").textContent = field.name;
    document.title = `${field.name} | CroSafe`;
    byId("field-summary").textContent = fieldSummary(field);
    byId("field-location").href = `https://www.openstreetmap.org/?mlat=${field.latitude}&mlon=${field.longitude}#map=16/${field.latitude}/${field.longitude}`;
    const list = byId("field-plantings");
    list.replaceChildren();
    if (!field.plantings.length) {
        const row = document.createElement("li");
        row.textContent = tr("No recorded plantings for this field yet.", "لا توجد زراعات مسجلة لهذا الحقل بعد.");
        list.append(row);
    }
    for (const planting of field.plantings) {
        const row = document.createElement("li");
        row.textContent = `${cropLabel(planting.crop)} · ${planting.planted_on}`;
        if (planting.projected_tonnes !== null) {
            row.append(tr(` · Estimated harvest (demo): ${planting.projected_tonnes} t`,
                ` · الحصاد المقدر (تجريبي): ${planting.projected_tonnes} طن`));
        }
        if (planting.crop === "wheat") {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = tr("View schedule", "عرض الجدول");
            button.addEventListener("click", () => {
                report.elements.day.value = planting.planted_on;
                report.elements.day.focus();
                report.requestSubmit();
            });
            row.append(" ", button);
        }
        list.append(row);
    }
    const scouting = catalog.crops[field.plantings[0]?.crop]?.info;
    byId("crop-scouting").textContent = scouting ? tr(...scouting) : "";
}

async function openField() {
    const version = ++fieldVersion;
    const id = /^#field\/(.+)$/.exec(location.hash)?.[1];
    currentField = undefined;
    byId("field-summary").textContent = "";
    invalidate();
    report.reset();
    waterForm.reset();
    advisorForm.reset();
    advisorButton.disabled = false;
    advisorStatus.textContent = "";
    advisorResult.replaceChildren();
    advice = undefined;
    byId("field-weather").disabled = false;
    byId("weather-events").replaceChildren();
    weatherStatus.textContent = "";
    fieldContent.hidden = true;
    document.title = "CroSafe | Customer dashboard";
    if (!id) return;
    byId("field-title").textContent = tr("Field", "الحقل");
    fieldStatus.textContent = tr("Loading field…", "جارٍ تحميل الحقل…");
    try {
        await ready;
        if (version !== fieldVersion) return;
        if (!catalog) throw new Error(tr("Could not load fields. Reload to try again.", "تعذّر تحميل الحقول. أعد تحميل الصفحة للمحاولة مجدداً."));
        const field = await api(`/v1/planning/fields/${encodeURIComponent(id)}`);
        if (version !== fieldVersion) return;
        currentField = field;
        renderField();
        fieldStatus.textContent = "";
        fieldContent.hidden = false;
        byId("field-title").focus();
        const planting = field.plantings[0];
        if (planting?.crop === "wheat") {
            report.elements.day.value = planting.planted_on;
            if (report.checkValidity()) report.requestSubmit();
        }
        byId("field-weather").click();
    } catch (error) {
        if (version === fieldVersion) fieldStatus.textContent = error.message;
    }
}

function renderAdvice() {
    if (!advice) return;
    advisorResult.replaceChildren();
    advisorStatus.textContent = {
        gemini: tr("Guidance selected with Gemini.", "اختار Gemini الإرشادات المناسبة."),
        local: tr("Field guidance from CroSafe. Gemini is disabled.", "إرشادات الحقل من CroSafe. خدمة Gemini غير مفعّلة."),
        unavailable: tr("Gemini is unavailable. Showing CroSafe field guidance.", "خدمة Gemini غير متاحة. تُعرض إرشادات الحقل من CroSafe."),
    }[advice.engine];
    const {context, actions} = advice;
    const planting = context.recorded_plantings[0];
    paragraph(advisorResult, planting
        ? tr(`Latest recorded crop: ${cropLabel(planting.crop)} · ${planting.planted_on}`,
            `آخر محصول مسجل: ${cropLabel(planting.crop)} · ${planting.planted_on}`)
        : tr("No past sowing date is recorded for this field.", "لا يوجد تاريخ زراعة سابق مسجل لهذا الحقل."));
    if (context.weather.status !== "live") {
        paragraph(advisorResult, tr("Live weather is unavailable for this advice.", "الطقس المباشر غير متاح لهذه النصيحة."));
    }
    if (!actions.length) {
        paragraph(advisorResult, tr("CroSafe has no guidance that answers this question. Try a field observation or a different topic.",
            "لا تتوفر إرشادات تجيب عن السؤال. صف ما تراه في الحقل أو اختر موضوعاً آخر."));
        return;
    }
    const list = document.createElement("ol");
    for (const action of actions) {
        const row = document.createElement("li");
        paragraph(row, (action.start ? `${action.start} – ${action.end} · ` : "") + tr(...action.action));
        if (action.scope) paragraph(row, tr(...action.scope));
        const link = document.createElement("a");
        link.href = action.source.url;
        link.textContent = action.source.citation;
        row.append(link);
        list.append(row);
    }
    advisorResult.append(list);
}

advisorForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (!currentField || advisorButton.disabled) return;
    const version = fieldVersion;
    const payload = Object.fromEntries(new FormData(advisorForm));
    advisorButton.disabled = true;
    advice = undefined;
    advisorResult.replaceChildren();
    advisorStatus.textContent = tr("Checking field data…", "جارٍ التحقق من بيانات الحقل…");
    try {
        const result = await api(`/v1/planning/fields/${currentField.id}/advisor`, writeOptions(payload));
        if (version !== fieldVersion) return;
        advice = result;
        renderAdvice();
    } catch (error) {
        if (version === fieldVersion) advisorStatus.textContent = error.message;
    } finally {
        if (version === fieldVersion) advisorButton.disabled = false;
    }
});

function renderReport() {
    if (!latest) return;
    options.replaceChildren();
    const {data, field, day} = latest;
    if (data.growth_stage) {
        const {title, age_days, season_days} = data.growth_stage;
        byId("growth-title").textContent = tr(...title);
        const progress = byId("growth-progress");
        progress.max = season_days;
        progress.value = Math.max(0, Math.min(age_days + 1, season_days));
        byId("growth-age").textContent = age_days >= 0 && age_days < season_days
            ? tr(`Day ${age_days + 1} of an estimated ${season_days}-day season`,
                `اليوم ${age_days + 1} من موسم تقديري مدته ${season_days} يوماً`)
            : tr(`Sowing date: ${day}`, `تاريخ الزراعة: ${day}`);
        byId("growth-stage").hidden = false;
    }
    const guide = document.createElement("article");
    guide.className = "panel";
    const heading = document.createElement("h3");
    heading.textContent = tr("Wheat planting guide", "دليل زراعة القمح");
    guide.append(heading);
    if (data.calendar) {
        paragraph(guide, tr("Planning dates follow FAO’s Mediterranean winter wheat example. Check the crop’s actual stage before acting.",
            "تتبع التواريخ مثال الفاو للقمح الشتوي المتوسطي. تحقق من مرحلة نمو المحصول الفعلية قبل التنفيذ."));
        paragraph(guide, tr(...data.calendar.water_action));
        const currentDay = today();
        for (const window of data.calendar.windows) {
            const title = document.createElement("h4");
            const active = window.start <= currentDay && currentDay <= window.end;
            const stageCard = document.createElement("section");
            stageCard.className = active ? "crop-stage crop-stage-active" : "crop-stage";
            if (active) stageCard.setAttribute("aria-current", "step");
            title.textContent = `${tr(...window.title)} · ${window.start} – ${window.end}` +
                (active ? tr(" · Current planning window", " · فترة التخطيط الحالية") : "");
            stageCard.append(title);
            paragraph(stageCard, tr(...window.fieldwork));
            paragraph(stageCard, tr("Fertilizer", "التسميد") + " · " + tr(...window.fertilizer));
            paragraph(stageCard, tr("Pests and disease", "الآفات والأمراض") + " · " + tr(...window.scouting));
            guide.append(stageCard);
        }
        const links = document.createElement("ul");
        for (const [label, url] of [
            ["FAO-56 · Mediterranean wheat calendar", "https://www.fao.org/4/x0490e/x0490e0b.htm"],
            ["Zhang and Oweis · Irrigation trials in Syria", "https://doi.org/10.1016/S0378-3774(98)00069-9"],
            ["Oweis et al. · Wheat sowing and nutrition in Syria", "https://doi.org/10.1016/S1161-0301(99)00036-2"],
            ["Virginia Tech Extension · Winter wheat nutrition", "https://www.pubs.ext.vt.edu/content/pubs_ext_vt_edu/en/SPES/spes-431/spes-431.html"],
            ["ICARDA · Sunn pest scouting", "https://mel.cgiar.org/reporting/download/hash/BziBmcpd"],
            ["CIMMYT · Wheat rust identification", "https://repository.cimmyt.org/bitstreams/6be935e5-7065-4368-ac13-b9ea8b0e66ed/download"],
        ]) {
            const li = document.createElement("li");
            const link = document.createElement("a");
            link.href = url;
            link.textContent = label;
            li.append(link);
            links.append(li);
        }
        guide.append(links);
    }
    for (const item of data.evidence ?? []) {
        paragraph(guide, tr(...item.action));
        paragraph(guide, tr(...item.finding));
        paragraph(guide, tr(...item.reference.scope));
        const source = document.createElement("a");
        source.href = item.reference.url;
        source.textContent = item.reference.citation;
        guide.append(source);
    }
    options.append(guide);
    status.textContent = tr("Demo harvest estimates · ", "تقديرات تجريبية للحصاد · ") +
        (data.options.length ? `${data.options.length} ${tr("available", "متاحة")}`
            : tr("No eligible crops", "لا توجد محاصيل متاحة")) +
        (data.blocked.length ? " · " + tr("Blocked by regional limit: ", "محجوبة بسبب الحد الإقليمي: ") +
            data.blocked.map(cropLabel).join("، ") : "");
    status.textContent += data.soil
        ? tr(` · GAEZ soil source value: ${data.soil.value}`, ` · قيمة التربة من GAEZ: ${data.soil.value}`)
        : tr(" · Soil layer pending", " · طبقة التربة قيد الإعداد");
    for (const item of data.options) {
        const card = document.createElement("article");
        card.className = "panel";
        const title = document.createElement("h3");
        title.textContent = cropLabel(item.crop);
        card.append(title);
        paragraph(card, tr(`Estimated harvest: ${item.tonnes} tonnes (demo)`, `الحصاد المقدّر: ${item.tonnes} طن (تجريبي)`));
        paragraph(card, item.suitability
            ? tr(`GAEZ context: source value ${item.suitability.value}`, `قيمة الملاءمة الأصلية من GAEZ: ${item.suitability.value}`)
            : tr("No local GAEZ layer configured for this crop.", "لا تتوفر طبقة GAEZ محلية لهذا المحصول."));
        paragraph(card, item.check_days
            ? tr(`Check soil moisture about every ${item.check_days} days. Use the moisture reading and local advice to decide when to irrigate.`,
                `افحص رطوبة التربة تقريباً كل ${item.check_days} أيام. حدّد موعد الري وفق الرطوبة وتوصيات الإرشاد المحلي.`)
            : tr("Rain-fed field. Monitor soil moisture and rainfall.", "حقل بعلي. راقب رطوبة التربة والأمطار."));
        paragraph(card, tr(...item.info));
        paragraph(card, tr("Why this crop? It passed the regional limit check and is in the demo crop set.",
            "لماذا هذا المحصول؟ اجتاز فحص الحد الإقليمي وهو ضمن قائمة المحاصيل التجريبية."));
        paragraph(card, tr("Base fertilizer decisions on a soil test and local extension advice.",
            "استند إلى تحليل التربة وتوصيات الإرشاد الزراعي لاختيار التسميد."));
        if (currentField.plantings.some(planting => planting.crop === item.crop && planting.planted_on === day)) {
            paragraph(card, tr("Planting already recorded for this date.", "الزراعة مسجلة لهذا التاريخ."));
            options.append(card);
            continue;
        }
        const confirm = document.createElement("button");
        confirm.textContent = tr("Confirm planting", "أكّد الزراعة");
        confirm.addEventListener("click", async () => {
            if (!window.confirm(tr(`Confirm ${title.textContent} for ${day}?`, `تأكيد زراعة ${title.textContent} بتاريخ ${day}؟`))) return;
            const payload = {field_id: field, crop: item.crop, planted_on: day};
            const fingerprint = JSON.stringify(payload);
            if (pendingPlanting?.fingerprint !== fingerprint) pendingPlanting = {fingerprint, id: crypto.randomUUID()};
            const version = fieldVersion;
            for (const button of options.querySelectorAll("button")) button.disabled = true;
            try {
                await api("/v1/planning/confirm", writeOptions({...payload, id: pendingPlanting.id}));
                pendingPlanting = undefined;
                if (version === fieldVersion) await openField();
            } catch (error) {
                if (version !== fieldVersion) return;
                status.textContent = error.message;
                for (const button of options.querySelectorAll("button")) button.disabled = false;
            }
        });
        card.append(confirm);
        options.append(card);
    }
}

function invalidate() {
    clearWater();
    reportVersion++;
    latest = undefined;
    byId("growth-stage").hidden = true;
    options.replaceChildren();
    status.textContent = "";
}
report.addEventListener("change", invalidate);
report.addEventListener("change", event => {
    if (event.target === report.elements.day && report.checkValidity()) report.requestSubmit();
});
const waterForm = byId("water-form");
const waterResult = byId("water-result");
let waterVersion = 0;
function clearWater() {
    waterVersion++;
    waterResult.replaceChildren();
}
function renderIrrigationSchedule(rows) {
    const heading = document.createElement("h4");
    heading.textContent = tr("Daily irrigation plan", "خطة الري اليومية");
    waterResult.append(heading);
    const next = rows.find(row => row.action === "irrigate" || row.action === "capacity" || row.action === "check");
    const summary = document.createElement("p");
    summary.className = "irrigation-next";
    summary.textContent = next?.action === "irrigate"
        ? tr(`Next possible watering: ${next.day}`, `الري المحتمل التالي: ${next.day}`)
        : next
            ? tr(`Review field conditions by ${next.day}`, `راجع حالة الحقل بحلول ${next.day}`)
            : tr("No watering projected in this forecast.", "لا يُتوقع ري خلال فترة التنبؤ.");
    waterResult.append(summary);
    paragraph(waterResult, tr(
        "Check soil moisture and actual rainfall before opening the water. Recalculate each morning. The plan assumes rain arrives before watering and uses an estimated irrigation efficiency.",
        "تحقق من رطوبة التربة والمطر الفعلي قبل فتح المياه. أعد الحساب كل صباح. تفترض الخطة هطول المطر قبل الري وتستخدم كفاءة ري تقديرية.",
    ));
    const scroll = document.createElement("div");
    scroll.className = "table-scroll";
    const table = document.createElement("table");
    const head = table.createTHead().insertRow();
    for (const label of [tr("Date", "التاريخ"), tr("Forecast rain (mm)", "المطر المتوقع (مم)"),
        tr("What to do", "الإجراء"), tr("Water to deliver (m³)", "مياه الري (م³)"), tr("Pump run time", "مدة تشغيل المضخة")]) {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = label;
        head.append(cell);
    }
    const body = table.createTBody();
    const number = new Intl.NumberFormat(document.documentElement.lang, {maximumFractionDigits: 2});
    const actions = {
        wait: tr("Keep water off", "أبقِ المياه مغلقة"),
        irrigate: tr("Water if soil check confirms", "اروِ إذا أكد فحص التربة الحاجة"),
        check: tr("Recheck soil before deciding", "أعد فحص التربة قبل اتخاذ القرار"),
        capacity: tr("Flow too low for a one-day refill", "التدفق غير كافٍ لتعويض العجز في يوم واحد"),
    };
    for (const row of rows) {
        const runtime = row.hours === null ? "—" : row.hours > 0 && row.hours < 1
            ? `${number.format(row.hours * 60)} ${tr("min", "دقيقة")}`
            : `${number.format(row.hours)} ${tr("hr", "ساعة")}`;
        const action = document.createElement("span");
        action.className = `irrigation-action irrigation-${row.action}`;
        action.textContent = actions[row.action];
        appendRow(body, [row.day, number.format(row.rain_mm), action,
            row.delivery_m3 === null ? "—" : number.format(row.delivery_m3), runtime]);
    }
    scroll.append(table);
    waterResult.append(scroll);
}
waterForm.addEventListener("change", clearWater);
waterForm.addEventListener("submit", async event => {
    event.preventDefault();
    clearWater();
    const version = waterVersion;
    const field = currentField?.id;
    if (!field) {
        waterResult.textContent = tr("Select a field first.", "اختر الحقل أولاً.");
        return;
    }
    const params = new URLSearchParams(new FormData(waterForm));
    if (!report.elements.day.value || !report.elements.day.checkValidity()) {
        waterResult.textContent = tr("Enter the wheat sowing date above first.", "أدخل تاريخ زراعة القمح أعلاه أولاً.");
        return;
    }
    params.set("planting_date", report.elements.day.value);
    const delivered = params.get("delivered");
    const retained = params.get("retained");
    params.delete("delivered");
    params.delete("retained");
    for (const key of ["depletion", "trigger", "flow_m3_h"]) {
        if (params.get(key) === "") params.delete(key);
    }
    if (retained !== "" && (delivered === "" || Number(retained) > Number(delivered))) {
        waterResult.textContent = tr("Enter delivered water at least as large as retained irrigation.", "أدخل كمية مياه موردة لا تقل عن المياه المحتجزة.");
        return;
    }
    if (!params.get("method")) params.delete("method");
    waterResult.textContent = tr("Loading climate and forecast data…", "جار تحميل بيانات المناخ والتوقعات…");
    try {
        const w = await api(`/v1/planning/fields/${field}/water-budget?${params}`);
        if (version !== waterVersion) return;
        waterResult.replaceChildren();
        if (w.irrigation_schedule) {
            renderIrrigationSchedule(w.irrigation_schedule);
            if (!params.has("flow_m3_h")) paragraph(waterResult, tr(
                "Enter the measured water flow to see pump run times.", "أدخل تدفق المياه المقاس لعرض مدة تشغيل المضخة.",
            ));
        } else {
            paragraph(waterResult, tr(
                "A daily plan needs an irrigated wheat field and both soil water readings.",
                "تتطلب الخطة اليومية حقل قمح مروي وقيمتي عجز الماء في التربة.",
            ));
        }
        const n = value => value.toFixed(1);
        if (delivered !== "") {
            paragraph(waterResult, tr("Recorded field delivery", "كمية الري المسجلة عند الحقل") + ` · ${n(Number(delivered))} m³`);
            if (retained !== "") paragraph(waterResult,
                tr("Recorded delivery minus irrigation retained in the root zone", "الفرق بين كمية الري الموردة والمحتجزة في منطقة الجذور") +
                ` · ${n(Number(delivered) - Number(retained))} m³`);
        }
        paragraph(waterResult, `${w.start} – ${w.end} · ET₀ ${n(w.et0_mm)} mm · Kc (${w.start}) ${w.kc.toFixed(2)}`);
        paragraph(waterResult, tr("Forecast precipitation", "الهطول المتوقع") + ` · ${n(w.rain_mm)} mm`);
        paragraph(waterResult, tr("Potential crop water use", "الاستهلاك المائي المحتمل للمحصول") + ` · ${n(w.crop_demand_m3)} m³`);
        if (w.moisture_checks && !w.irrigation_schedule) {
            const [dry, wet] = w.moisture_checks;
            const beyond = tr("beyond forecast", "بعد فترة التوقع");
            paragraph(waterResult, tr("Estimated date to reach the soil-moisture threshold", "التاريخ المقدر لبلوغ عتبة رطوبة التربة") +
                ` · ${dry ?? beyond} – ${wet ?? beyond}`);
            paragraph(waterResult, tr("Check soil moisture on or before the earlier date. The estimates credit none or all of the forecast rain.",
                "افحص رطوبة التربة في التاريخ الأقرب أو قبله. يفترض التقدير عدم الاستفادة من الأمطار المتوقعة أو الاستفادة منها بالكامل."));
        }
        if (w.historical_samples) {
            paragraph(waterResult, tr("Same dates in prior years", "التواريخ نفسها في السنوات السابقة") +
                ` (n=${w.historical_samples}) · ET₀ ${n(w.history_et0_mm)} mm · ` +
                tr("precipitation", "الهطول") + ` ${n(w.history_rain_mm)} mm`);
            if (w.et0_mm - w.rain_mm > w.history_et0_mm - w.history_rain_mm)
                paragraph(waterResult, tr("The forecast reference water deficit exceeds the historical average. Check root-zone moisture before deciding on irrigation.",
                    "يتجاوز العجز المائي المرجعي المتوقع متوسط السنوات السابقة. افحص رطوبة منطقة الجذور قبل اتخاذ قرار الري."));
        } else paragraph(waterResult, tr("Historical comparison unavailable.", "المقارنة التاريخية غير متاحة."));
        if (w.gross_m3) {
            const range = pair => pair.map(n).join(" – ") + " m³";
            paragraph(waterResult, tr("Estimated field irrigation delivery", "مياه الري المقدرة عند الحقل") + " · " + range(w.gross_m3));
            paragraph(waterResult, tr("Estimated field application losses", "فواقد تطبيق الري المقدرة") + " · " + range(w.application_loss_m3));
            paragraph(waterResult, tr("The range credits all or none of the forecast precipitation, with no contribution from stored soil water. Check soil moisture before using these figures. Some field losses may return to groundwater.",
                "يفترض النطاق الاستفادة من كامل الهطول المتوقع أو عدم الاستفادة منه ودون احتساب مخزون التربة. تحقق من رطوبة التربة قبل استخدام القيم. قد يعود بعض الفاقد إلى المياه الجوفية."));
        }
    } catch (error) {
        if (version === waterVersion) waterResult.textContent = error.message;
    }
});
report.addEventListener("submit", async event => {
    event.preventDefault();
    invalidate();
    const version = reportVersion;
    const {day, soil} = Object.fromEntries(new FormData(report));
    const field = currentField?.id;
    if (!field) return;
    status.textContent = tr("Loading recommendations…", "جارٍ تحميل التوصيات…");
    try {
        const data = await api(`/v1/planning/fields/${field}/recommendations?day=${day}&crop=wheat&soil=${encodeURIComponent(soil)}`);
        if (version !== reportVersion) return;
        latest = {data, field, day};
        renderReport();
    } catch (error) {
        if (version === reportVersion) status.textContent = error.message;
    }
});

byId("field-weather").addEventListener("click", async () => {
    const button = byId("field-weather");
    const field = currentField?.id;
    if (!field) {
        weatherStatus.textContent = tr("Select a field first.", "اختر حقلاً أولاً.");
        return;
    }
    const version = fieldVersion;
    button.disabled = true;
    weatherStatus.textContent = tr("Checking forecast…", "جارٍ فحص التوقعات…");
    byId("weather-events").replaceChildren();
    try {
        const result = await api(`/v1/planning/fields/${field}/weather`);
        if (version !== fieldVersion) return;
        if (result.source === "synthetic") {
            weatherStatus.textContent = tr("Demo weather is active. Enable live weather for field alerts.",
                "الطقس التجريبي نشط. فعّل الطقس المباشر للحصول على تنبيهات الحقل.");
            return;
        }
        weatherStatus.textContent = result.source +
            (result.events.length ? "" : tr(" · No alert thresholds met", " · لا تنبيهات حسب العتبات الحالية"));
        for (const item of result.events) {
            const row = document.createElement("li");
            row.textContent = `${item.start} – ${item.end} · ${eventLabel(item.kind)} · ${tr(...item.guidance)}`;
            byId("weather-events").append(row);
        }
    } catch (error) {
        if (version === fieldVersion) weatherStatus.textContent = error.message;
    } finally {
        if (version === fieldVersion) button.disabled = false;
    }
});

let offset = 0;
async function loadPlantings(more = false) {
    const button = byId("more");
    button.disabled = true;
    try {
        const page = await api(`/v1/customer/plantings?limit=100&offset=${more ? offset : 0}`);
        if (!more) {
            byId("rows").replaceChildren();
            offset = 0;
        }
        for (const item of page) appendRow(byId("rows"), [
            cropLabel(item.crop), item.planted_on, item.area_ha, `${item.latitude}, ${item.longitude}`,
        ]);
        offset += page.length;
        button.hidden = page.length < 100;
        byId("records-status").textContent = offset ? "" : tr("No confirmed plantings yet.", "لا توجد زراعات مؤكدة بعد.");
    } catch (error) {
        byId("records-status").textContent = error.message;
    } finally {
        button.disabled = false;
    }
}
byId("more").addEventListener("click", () => loadPlantings(true));
document.addEventListener("crosafe:view", event => {
    if (event.detail === "plantings" && catalog) loadPlantings();
    openField();
});
document.addEventListener("crosafe:language", () => {
    if (catalog) renderFields();
    if (currentField) renderField();
    renderAdvice();
    renderReport();
    if (location.hash === "#plantings" && catalog) loadPlantings();
});
const ready = initialize();
ready.then(() => {
    if (location.hash === "#plantings" && catalog) loadPlantings();
});
