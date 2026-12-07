# Предпросмотр черновиков: установка на сервер

Что это даёт: в редакторе у записи на проверке кнопка «Проверить предварительный просмотр»
открывает собранную страницу — так, как она будет выглядеть после публикации.

Как устроено: `ops/preview.py` раз в минуту смотрит открытые записи редактора (PR из веток `cms/...`),
собирает для каждой копию сайта в `/srv/posle-preview/pr-<номер>/` и ставит коммиту отметку
`posle-preview` со ссылкой. Редактор находит страницу по этой отметке (`preview_context` в `static/admin/config.yml`).

Почему отдельный домен. В текстах разрешён HTML (`unsafe = true` в `hugo.toml`), а черновик ещё никто
не одобрил. На posle.ai он открывался бы на том же адресе, где редактор хранит вход в GitHub.
Поэтому предпросмотр живёт на `preview.posle.ai`. Из ветки черновика берутся только `content/`
и `static/images/uploads/`; шаблоны и стили всегда из `main`.

Черновики не секретны: репозиторий публичный, тексты и так видны в PR. Домен закрыт от поисковиков.

## Шаги

1. **DNS.** В Cloudflare A-запись `preview` → тот же адрес, что у posle.ai, облачко серое.

2. **Токен GitHub.** Settings → Developer settings → Fine-grained tokens. Только репозиторий
   `grechin-lab/posleai-site`; права: Commit statuses — Read and write, Pull requests — Read-only.

   ```
   printf 'GITHUB_TOKEN=github_pat_...\n' > /etc/posle-preview.env
   chown root:posle-build /etc/posle-preview.env && chmod 640 /etc/posle-preview.env
   ```

3. **Скрипт и папки.**

   ```
   install -m 755 ops/preview.py /usr/local/bin/posle-preview
   install -d -o posle-build -g posle-build /opt/posle-preview-src /srv/posle-preview /var/tmp/posle-preview
   ```

4. **Проверка без отметок в GitHub.**

   ```
   sudo -u posle-build env $(cat /etc/posle-preview.env) posle-preview --dry-run
   ls /srv/posle-preview
   ```

5. **Таймер.** `/etc/systemd/system/posle-preview.service`:

   ```
   [Unit]
   Description=posle.ai: предпросмотр черновиков
   [Service]
   Type=oneshot
   User=posle-build
   EnvironmentFile=/etc/posle-preview.env
   ExecStart=/usr/local/bin/posle-preview
   ```

   `/etc/systemd/system/posle-preview.timer`:

   ```
   [Unit]
   Description=posle.ai: предпросмотр черновиков, раз в минуту
   [Timer]
   OnBootSec=2min
   OnUnitActiveSec=1min
   [Install]
   WantedBy=timers.target
   ```

   ```
   systemctl daemon-reload && systemctl enable --now posle-preview.timer
   ```

6. **Caddy.** Добавить блок и проверить `caddy validate` перед перезагрузкой. Сначала ищем файл
   в предпросмотре, иначе отдаём с основного сайта: шрифты и картинки, на которые страницы
   ссылаются от корня (`/fonts/...`, `/images/...`), лежат там.

   ```
   preview.posle.ai {
   	header X-Robots-Tag "noindex, nofollow"
   	@draft file {
   		root /srv/posle-preview
   		try_files {path} {path}/index.html
   	}
   	handle @draft {
   		root * /srv/posle-preview
   		file_server
   	}
   	handle {
   		root * /srv/posle
   		file_server
   	}
   }
   ```

   Этот блок на сервере не проверялся: скрипт и сборка проверены, конфигурация Caddy написана по документации.

## Если что-то не так

- Журнал: `journalctl -u posle-preview -n 50`.
- Кнопка в редакторе крутится: у коммита записи нет отметки `posle-preview` (видно в PR, внизу, в списке проверок).
- Отметка не ставится (ошибка 403/404 в журнале): у токена нет права Commit statuses.
- Пересобрать всё заново: `rm -rf /srv/posle-preview/pr-*`.
