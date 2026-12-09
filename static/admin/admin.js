/* Доработки редактора posle.ai поверх Decap CMS:
   1) адрес материала латиницей — сам, из заголовка;
   2) правая панель просмотра в оформлении сайта;
   3) импорт текста из .docx (Word или Google Docs → Файл → Скачать → .docx). */
(function () {
  'use strict';
  var CMS = window.CMS;
  var h = window.h;

  /* ——— 1. Адрес латиницей ——— */
  var TR = { а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'e', ж: 'zh', з: 'z', и: 'i', й: 'y', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'h', ц: 'c', ч: 'ch', ш: 'sh', щ: 'shch', ъ: '', ы: 'y', ь: '', э: 'e', ю: 'yu', я: 'ya' };
  var SLUG_MAX = 60;

  function translit(text) {
    var s = String(text || '').toLowerCase().split('').map(function (c) {
      return Object.prototype.hasOwnProperty.call(TR, c) ? TR[c] : c;
    }).join('');
    s = s.normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    if (s.length > SLUG_MAX) {
      var cut = s.slice(0, SLUG_MAX + 1);
      var i = cut.lastIndexOf('-');
      s = (i > 20 ? cut.slice(0, i) : s.slice(0, SLUG_MAX)).replace(/-+$/g, '');
    }
    return s;
  }
  window.posleTranslit = translit;

  /* Обход ошибки Decap 3.19 «Invalid value used as weak map key» при публикации.
     После публикации Decap перезагружает запись, и на мгновение в редакторе нет коллекции:
     поля с картинками кладут undefined в WeakMap и роняют редактор (сама публикация уже прошла).
     Пропускаем только пустые ключи — для остальных WeakMap работает как обычно. */
  (function () {
    var set = WeakMap.prototype.set;
    WeakMap.prototype.set = function (key, value) {
      if (key === undefined || key === null) return this;
      return set.call(this, key, value);
    };
  })();

  var SLUG_COLLECTIONS = ['articles', 'cases'];
  CMS.registerEventListener({
    name: 'preSave',
    handler: function (ctx) {
      var entry = ctx.entry;
      if (SLUG_COLLECTIONS.indexOf(entry.get('collection')) === -1) return;
      var data = entry.get('data');
      var current = String(data.get('slug') || '').trim();
      var next = '';
      if (current) next = translit(current);
      else if (entry.get('newRecord')) next = translit(data.get('title'));
      if (!next || next === current) return;
      return data.set('slug', next);
    },
  });

  /* ——— 2. Просмотр в оформлении сайта ——— */
  var MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
  function dateRu(value) {
    var d = value ? new Date(value) : null;
    if (!d || isNaN(d.getTime())) return '';
    return d.getDate() + ' ' + MONTHS[d.getMonth()] + ' ' + d.getFullYear();
  }
  function plain(value) { return value && value.toJS ? value.toJS() : value; }

  function ArticlePreview(props) {
    var data = props.entry.get('data');
    var get = function (k) { return data.get(k); };
    var photo = get('photo');
    var related = plain(get('related')) || [];
    var meta = [get('author') || 'Сергей Гречин', dateRu(get('date'))].filter(Boolean).join(', ');
    return h('div', { className: 'site' },
      h('div', { className: 'wrap' },
        h('article', { className: 'art' },
          h('h1', {}, get('title') || get('name') || ''),
          h('p', { className: 'meta' }, h('span', { style: { fontSize: '14px' } }, meta)),
          photo ? h('figure', { className: 'ph' },
            h('img', { src: props.getAsset(photo).toString(), alt: get('photo_alt') || '' }),
            get('photo_caption') ? h('figcaption', {}, get('photo_caption')) : null) : null,
          get('lead') ? h('p', { className: 'lead' }, get('lead')) : null,
          props.widgetFor('body'),
          related.length ? h('section', { className: 'rel' },
            h('h2', {}, 'По теме'),
            h('ul', {}, related.map(function (r, i) {
              return h('li', { key: i }, h('a', { href: r.url }, r.title), r.note ? h('span', {}, r.note) : null);
            }))) : null
        )
      )
    );
  }
  ['articles', 'cases', 'about'].forEach(function (name) { CMS.registerPreviewTemplate(name, ArticlePreview); });

  /* Стили сайта собираются с хэшем в имени, поэтому адрес берём с главной страницы. */
  function siteStylesheet() {
    return fetch('/', { credentials: 'omit' })
      .then(function (r) { return r.ok ? r.text() : ''; })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, 'text/html');
        var link = doc.querySelector('link[rel="stylesheet"]');
        return link ? link.getAttribute('href') : null;
      })
      .catch(function () { return null; });
  }

  /* ——— 3. Импорт из .docx ——— */
  function docxToFields(arrayBuffer) {
    var images = 0;
    var options = {
      styleMap: ["p[style-name='Title'] => h1.doc-title:fresh", "p[style-name='Subtitle'] => p.doc-subtitle:fresh"],
      convertImage: window.mammoth.images.imgElement(function () { images += 1; return Promise.resolve({ src: '' }); }),
    };
    return window.mammoth.convertToHtml({ arrayBuffer: arrayBuffer }, options).then(function (result) {
      var doc = new DOMParser().parseFromString('<div id="r">' + result.value + '</div>', 'text/html');
      var root = doc.getElementById('r');
      var each = function (sel, fn) { Array.prototype.slice.call(root.querySelectorAll(sel)).forEach(fn); };

      each('img', function (el) { el.remove(); });
      each('a', function (el) { if (!el.getAttribute('href')) el.replaceWith.apply(el, Array.prototype.slice.call(el.childNodes)); });
      each('p,h1,h2,h3,h4,h5,h6,li', function (el) { if (!el.textContent.trim() && !el.querySelector('br')) el.remove(); });
      each('p', function (el) { if (!el.textContent.trim()) el.remove(); });

      /* Таблицы: в ячейках без абзацев, первая строка — шапка (иначе Markdown-таблица не получится). */
      each('td p, th p', function (el) { el.replaceWith.apply(el, Array.prototype.slice.call(el.childNodes).concat([doc.createTextNode(' ')])); });
      each('table', function (table) {
        if (table.querySelector('th')) return;
        var row = table.querySelector('tr');
        if (!row) return;
        Array.prototype.slice.call(row.children).forEach(function (cell) {
          var th = doc.createElement('th');
          th.innerHTML = cell.innerHTML;
          cell.replaceWith(th);
        });
      });

      var out = { title: '', lead: '', body: '', images: images };

      var first = root.firstElementChild;
      if (first && (first.matches('h1') || first.classList.contains('doc-title'))) {
        out.title = first.textContent.replace(/\s+/g, ' ').trim();
        first.remove();
      }
      var sub = root.querySelector('p.doc-subtitle');
      if (sub) { out.lead = sub.textContent.replace(/\s+/g, ' ').trim(); sub.remove(); }

      /* Подзаголовки, набранные просто жирным абзацем, считаем подзаголовками. */
      if (!root.querySelector('h1,h2,h3,h4,h5,h6')) {
        each('p', function (p) {
          var only = p.children.length === 1 && p.firstElementChild.matches('strong') &&
            p.textContent.trim() === p.firstElementChild.textContent.trim();
          var text = p.textContent.trim();
          if (only && text.length <= 100 && !/[.,;:]$/.test(text)) {
            var hd = doc.createElement('h2');
            hd.textContent = text;
            p.replaceWith(hd);
          }
        });
      }

      /* На сайте h1 — это заголовок материала, поэтому в тексте старший уровень — h2. */
      var levels = Array.prototype.slice.call(root.querySelectorAll('h1,h2,h3,h4,h5,h6')).map(function (el) { return +el.tagName[1]; });
      if (levels.length) {
        var shift = 2 - Math.min.apply(null, levels);
        each('h1,h2,h3,h4,h5,h6', function (el) {
          var lvl = Math.min(4, +el.tagName[1] + shift);
          var hd = doc.createElement('h' + lvl);
          hd.textContent = el.textContent.replace(/\s+/g, ' ').trim();
          el.replaceWith(hd);
        });
      }

      var td = new window.TurndownService({ headingStyle: 'atx', bulletListMarker: '-', emDelimiter: '*', strongDelimiter: '**', hr: '---' });
      if (window.turndownPluginGfm) td.use(window.turndownPluginGfm.tables);
      out.body = td.turndown(root.innerHTML).replace(/ /g, ' ').replace(/^(\s*)([-*]|\d+\.)\s{2,}/gm, '$1$2 ').replace(/\n{3,}/g, '\n\n').trim() + '\n';
      return out;
    });
  }
  window.posleDocxToFields = docxToFields;

  function importDocx(ctx) {
    var input = document.createElement('input');
    input.type = 'file';
    input.accept = '.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    input.style.display = 'none';
    input.setAttribute('data-posle-docx', '1');
    document.body.appendChild(input);
    input.addEventListener('change', function () {
      var file = input.files && input.files[0];
      input.remove();
      if (!file) return;
      if (!/\.docx$/i.test(file.name)) {
        window.alert('Нужен файл .docx. Google Docs: Файл → Скачать → Microsoft Word (.docx).');
        return;
      }
      if (!window.mammoth || !window.TurndownService) {
        window.alert('Импорт недоступен: не загрузились библиотеки. Обновите страницу и попробуйте ещё раз.');
        return;
      }
      file.arrayBuffer().then(docxToFields).then(function (res) {
        var entry = ctx.entry;
        var data = (entry && entry.data) || {};
        if (String(data.body || '').trim() &&
          !window.confirm('В поле «Текст» уже есть содержимое. Заменить его текстом из файла?')) return;
        var has = function (name) { return entry.fields.some(function (f) { return f.name === name; }); };
        var patches = [{ path: 'body', value: res.body }];
        var notes = [];
        if (res.title && has('title') && !String(data.title || '').trim()) {
          patches.push({ path: 'title', value: res.title });
          notes.push('Заголовок перенесён в поле «Заголовок».');
        } else if (res.title) {
          notes.push('Заголовок из файла («' + res.title + '») не подставлен: поле уже заполнено.');
        }
        if (res.lead && has('lead') && !String(data.lead || '').trim()) {
          patches.push({ path: 'lead', value: res.lead });
          notes.push('Подзаголовок документа перенесён в «Лид».');
        }
        var result = ctx.applyFieldPatch(patches);
        if (result.rejected && result.rejected.length) {
          window.alert('Не удалось вставить текст: ' + result.rejected.map(function (r) { return r.path + ' — ' + r.reason; }).join('; '));
          return;
        }
        if (res.images) notes.push('Картинок в файле: ' + res.images + '. Они не переносятся — загрузите их кнопкой изображения в тексте.');
        notes.unshift('Текст из «' + file.name + '» вставлен. Проверьте его и нажмите «Сохранить».');
        window.alert(notes.join('\n\n'));
      }).catch(function (err) {
        window.alert('Не получилось прочитать файл: ' + (err && err.message ? err.message : err));
      });
    });
    input.click();
  }

  if (CMS.registerFieldAction) {
    CMS.registerFieldAction({
      id: 'posle-docx-import',
      label: 'Загрузить из .docx',
      title: 'Вставить текст из файла Word или Google Docs (.docx)',
      isAvailable: function (ctx) { return ctx.field && ctx.field.name === 'body' && ctx.field.widget === 'markdown'; },
      onClick: importDocx,
    });
  }

  siteStylesheet().then(function (href) {
    if (href) CMS.registerPreviewStyle(href);
    CMS.registerPreviewStyle('.site{min-height:100vh}.art h1{margin-top:32px}', { raw: true });
    CMS.init();
  });
})();
