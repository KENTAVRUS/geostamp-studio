const lessons = [
  [0, ".hero [data-go='1']", "Начните с фотографий", "Откройте список и добавьте один снимок или целую папку. Все правки сохраняются в копиях. Кнопки внизу плашки проведут по программе без записи файлов."],
  [0, "#saveProject", "Сохраните работу", "Введите название слева вверху. Эта кнопка запомнит пути к оригиналам, настройки редактора и план. Открыть проект снова можно на главной странице."],
  [1, "#files", "Импорт снимков", "Выберите один или несколько файлов. Для целой серии нажмите «Из папки». Флажок «Подпапки» включает вложенные каталоги. Можно перетащить файлы прямо в окно."],
  [1, "#toEditor", "Обработка по желанию", "Отметьте нужные строки и откройте редактор. Для одного кадра нажмите «Изменить» в его строке. Если вид снимков вас устраивает, сразу переходите к карте."],
  [10, "#scope", "Один кадр или вся серия", "Слева выберите пример для просмотра, справа — область применения. «Вся серия» включает даже скрытые фильтром строки. У отмеченных фото будут одинаковые настройки."],
  [10, "#mirror", "Кадр и поворот", "Отражение меняет местами левую и правую стороны. Положительный угол поворачивает по часовой стрелке. Ниже укажите, сколько процентов убрать с каждой стороны после поворота."],
  [10, "#colors", "Свет и цвет", "Яркость меняет освещение, контраст — разницу между светом и тенью. Насыщенность 0 даёт чёрно-белый кадр. Отрицательная теплота добавляет синий, положительная — красный. Для сравнения включите «Оригинал»."],
  [10, "#edge", "Размер и сжатие", "Длинная сторона задаётся в пикселях. Вторая рассчитывается автоматически. Оставьте 0 для исходного масштаба. Чем ниже качество JPEG, тем заметнее следы сжатия."],
  [10, "#strip", "Исходные метаданные", "Очистка EXIF удалит в копии сведения камеры, дату и GPS из этого блока. XMP и IPTC могут сохранять личные данные. Если продолжите работу с картой, GeoStamp запишет новые метки из плана."],
  [10, "#applyPhoto", "Как сохранить результат", "«Применить к проекту» запоминает правки для будущих копий с геометками. «Сохранить JPEG» сразу выводит кадры в папку без новых меток. «Убрать правки» отменяет настройки выбранных снимков."],
  [2, "#query", "Найдите место", "Введите город и нажмите кнопку поиска или укажите широту и долготу через запятую. Для поиска по названию и загрузки карты нужен интернет."],
  [2, "#map", "Нарисуйте область", "F11 разворачивает и сворачивает карту. Для выхода также подойдёт Esc. Выберите прямоугольник или многоугольник. Для многоугольника отметьте вершины и замкните контур щелчком по первой точке. Чтобы вырезать зону, включите «Исключить новую» перед рисованием."],
  [2, "#space", "Распределите точки", "Задайте минимальную дистанцию между точками и отступ от границы. Если точки не помещаются, расширьте область или уменьшите ограничения. Seed позволяет повторить распределение."],
  [3, "#tz", "Настройте местное время", "Укажите диапазон дат, часовой пояс и часы съёмки. Снимите отметки с ненужных дней недели. Минимальный интервал определяет, насколько близко могут стоять два времени."],
  [3, "#make", "Подготовьте план", "Выберите режим распределения времени. Кнопка рассчитает координаты и даты для отмеченных строк, а без выделения — для всех фото. На диск пока ничего не записывается."],
  [4, "#regen", "Сверьте значения", "Сравните старые и новые данные. Щёлкните по имени для ручной правки. «Новый GPS» и «Новое время» меняют выбранные строки. «Пересоздать всё» заменит весь план."],
  [5, "#save", "Выберите папку", "Можно сложить копии вместе, сохранить структуру подпапок или записать рядом с исходниками. Отдельный флажок управляет примечанием GeoStamp в описании."],
  [5, "#run", "Создайте копии", "Для каждого снимка нужны точка и время. Запись охватывает весь проект. Правки редактора применятся только к помеченным кадрам. Можно поставить работу на паузу или повторить файлы с ошибками."],
  [6, "#formats", "Получите отчёт", "XLSX удобен для Excel, CSV — для таблиц, JSON — для программ, GeoJSON — для карт. Сгенерированные точки и даты отмечены как синтетические и не подтверждают фактическое место съёмки."],
  [7, "#history", "Вернитесь к предыдущей серии", "Здесь появятся запуски записи с геометками. «Открыть план» восстановит список и параметры. Сохраните текущий проект перед переключением."],
  [8, "#saveTemplate", "Сохраните шаблон", "Введите имя для настроек карты, времени и вывода. Шаблон можно применить к другой серии или передать через JSON. Индивидуальные правки снимков остаются в проекте."],
  [9, "#hints", "Обучение завершено", "Здесь можно изменить тему, масштаб, число потоков и формат отчёта. Отключите подсказки ниже, чтобы они не появлялись при старте. Кнопка «Обучение» вверху всегда доступна."],
];
let tipIndex = 0, targetTip, returnPage;
function initCoach(enabled) {
  $("hints").checked = enabled;
  $("hints").onchange = () => api("hints", {enabled:$("hints").checked});
  $("learn").onclick = startCoach;
  $("hints").addEventListener("change", () => { $("noHints").checked = !$("hints").checked; });
  $("noHints").onchange = () => {
    $("hints").checked = !$("noHints").checked;
    $("hints").onchange();
  };
  $("dismiss").onclick = finishCoach;
  $("prevTip").onclick = () => lesson(tipIndex - 1);
  $("nextTip").onclick = () => {
    if (tipIndex < lessons.length - 1) return lesson(tipIndex + 1);
    finishCoach();
  };
  window.addEventListener("resize", placeCoach);
  document.querySelector("article").addEventListener("scroll", placeCoach);
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && targetTip) finishCoach();
  });
}

function startCoach() {
  if (current === 10 && photoDirty) return notify("Сначала примените или сохраните правки.");
  returnPage = current;
  lesson(0);
}
function closeCoach() {
  targetTip?.classList.remove("spotlight");
  targetTip = null;
  $("coach").hidden = true;
}
function finishCoach() {
  closeCoach();
  show(returnPage);
}
function lesson(i) {
  closeCoach();
  tipIndex = i;
  const [page, selector, name, description] = lessons[i];
  show(page, true);
  targetTip = document.querySelector(selector);
  targetTip.classList.add("spotlight");
  targetTip.scrollIntoView({block:"center",inline:"nearest"});
  $("lesson").textContent = "ШАГ " + (i + 1) + " / " + lessons.length;
  $("topic").textContent = name;
  $("explain").textContent = description;
  $("prevTip").disabled = !i;
  const last = i === lessons.length - 1;
  $("lastHint").hidden = !last;
  $("noHints").checked = !$("hints").checked;
  $("nextTip").textContent = last ? "Готово ✓" : "Далее →";
  $("coach").hidden = false;
  placeCoach();
  setTimeout(placeCoach, 230);
}
function placeCoach() {
  if (!targetTip) return;
  const box = $("coach"), rect = targetTip.getBoundingClientRect();
  const zoom = +getComputedStyle(document.body).zoom || 1;
  const w = box.offsetWidth, h = box.offsetHeight;
  const x = (rect.left + rect.width / 2) / zoom;
  const y = (rect.top + rect.height / 2) / zoom;
  const W = innerWidth / zoom, H = innerHeight / zoom;
  const clamp = (v, limit) => Math.max(12, Math.min(v, limit - 12));
  const below = H - rect.bottom / zoom >= h + 30;
  const above = rect.top / zoom >= h + 30;
  let left = clamp(x - w/2, W-w), top;
  if (below || above) {
    top = below ? rect.bottom / zoom + 18 : rect.top / zoom - h - 18;
    box.dataset.arrow = below ? "up" : "down";
    box.style.setProperty("--pointer", clamp(x-left, w-15)+"px");
  } else {
    const right = x < W/2;
    left = clamp(right ? rect.right/zoom+18 : rect.left/zoom-w-18, W-w);
    top = clamp(y-h/2, H-h);
    box.dataset.arrow = right ? "left" : "right";
    box.style.setProperty("--pointer", clamp(y-top,h-15)+"px");
  }
  box.style.left = left+"px";
  box.style.top = top+"px";
}
