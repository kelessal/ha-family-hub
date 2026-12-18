# Family Hub for Home Assistant

[Türkçe](#türkçe) · [English](#english)

---

## Türkçe

Family Hub'daki bir belgeyi (PDF, JPEG, PNG) evin IPP yazıcısından basan Home Assistant entegrasyonu. Family Hub başka bir evin ağına ulaşamaz; yazdırma işini o evin Home Assistant'ına `family_hub.print` servisiyle verir. Bu entegrasyon belgeyi Family Hub'dan tek kullanımlık bir token'la indirir, yazıcıya IPP `Print-Job` ile gönderir, işi izler ve sonucu Family Hub'a geri yazar.

### Kurulum (HACS)

1. HACS → sağ üstteki menü → **Özel depolar** → depo adresi `https://github.com/kelessal/ha-family-hub`, tür **Entegrasyon**.
2. HACS'ta **Family Hub**'ı indirin, Home Assistant'ı yeniden başlatın.
3. **Ayarlar → Cihazlar ve hizmetler → Entegrasyon ekle → Family Hub**.
   - **Family Hub adresi**: varsayılan `https://home-ai-center.com`. Yazdırma işi yalnız indirme ve sonuç adresleri bu adresle aynı kökendeyse (şema, sunucu, port) kabul edilir.
   - **Yazıcı adresi** (isteğe bağlı): `ipp://` ya da `ipps://` adresi, ör. CUPS kuyruğu için `ipp://192.168.1.10:631/printers/ofis`.
4. Ağda `_ipp._tcp` ya da `_ipps._tcp` ile duyurulan yazıcılar **Bulunanlar** altında önerilir; **Ekle** deyince Family Hub girişine katılır.
5. Yazıcı eklemek, çıkarmak ve adresi değiştirmek için entegrasyonun **Yapılandır** menüsü.

Elle kurulum: `custom_components/family_hub` klasörünü Home Assistant'ın `config/custom_components/` klasörüne kopyalayın.

En az Home Assistant 2026.10 gerekir. IPP kütüphanesi `aioipp`'i çekirdeğin IPP entegrasyonuyla paylaşır, kendi sürümünü kurmaz (en az 0.19.3).

### Yazıcı varlıkları

Her yazıcı için bir `sensor` varlığı açılır. Durumu IPP `printer-state`'tir: `idle` (Boşta), `printing` (Basıyor), `stopped` (Durdu); yazıcı cevap vermezse kullanılamaz. Dakikada bir okunur.

| Öznitelik | Anlamı |
|---|---|
| `family_hub_printer` | Her zaman `true`; Family Hub yazıcıları bununla tanır |
| `color` | Yazıcı renkli basabiliyor mu (`color-supported`) |
| `sides` | Desteklenen yüzler (`sides-supported`), ör. `one-sided`, `two-sided-long-edge` |
| `media` | Desteklenen kâğıtlar (`media-supported`, en çok 40) |
| `document_format_supported` | Kabul ettiği belge türleri |
| `uri` | Yazıcının IPP adresi |
| `message` | Yazıcının durum mesajı |

### Servis: `family_hub.print`

Family Hub kendisi çağırır; elle çağırmak gerekmez.

| Alan | Zorunlu | Açıklama |
|---|---|---|
| `printer` | evet | Yazıcının sensör varlığı (`sensor.…`) |
| `job_id` | evet | Family Hub'daki işin kimliği |
| `url` | evet | Belgenin indirileceği adres (`…/api/print/jobs/<id>/file`) |
| `result_url` | evet | Sonucun yazılacağı adres (`…/api/print/jobs/<id>/result`) |
| `token` | evet | İşin tek kullanımlık token'ı |
| `document_name` | hayır | Yazıcıdaki iş adı |
| `content_type` | evet | `application/pdf`, `image/jpeg`, `image/png` |
| `copies` | hayır | 1–20, varsayılan 1 |
| `sides` | hayır | `one-sided`, `two-sided-long-edge`, `two-sided-short-edge` |
| `color_mode` | hayır | `auto`, `color`, `monochrome` |
| `media` | hayır | IPP kâğıt adı, ör. `iso_a4_210x297mm` |

Akış:

1. `url` ve `result_url` yapılandırılan Family Hub adresiyle aynı kökenden değilse çağrı hata verir (SSRF'ye karşı). Bilinmeyen yazıcı da hata verir. Bunun dışında servis hemen döner, iş arka planda yürür.
2. Yazıcıya ulaşılır (`Get-Printer-Attributes`).
3. Belge `GET url` ile `Authorization: Bearer <token>` başlığıyla indirilir: 60 sn zaman aşımı, en çok 50 MB, yönlendirme izlenmez.
4. Belge IPP `Print-Job` ile gönderilir. Yazıcının desteklemediği `sides`, `color_mode` ve `media` gönderilmez.
5. İş `Get-Job-Attributes` ile 5 sn arayla en çok 10 dakika izlenir.
6. Her durum `POST result_url`'e aynı Bearer token'la yazılır:

   ```json
   {"status": "printing" | "printed" | "failed", "message": "…", "printer_job": "123"}
   ```

   `message` yalnız hatada (en çok 500 karakter), `printer_job` yazıcının iş numarası (biliniyorsa). Aynı içerik Home Assistant olayı `family_hub_print_result` olarak da atılır (`job_id`, `printer` alanlarıyla).

Token ve belge içeriği loglanmaz. Not: Home Assistant servis çağrılarını olay olarak kaydedebilir; token 10 dakika geçerli ve tek kullanımlık olduğundan bu kayıt sonradan işe yaramaz.

### Lisans

MIT

---

## English

A Home Assistant integration that prints a document (PDF, JPEG, PNG) from Family Hub on the home's IPP printer. Family Hub cannot reach another home's network; it hands the job to that home's Home Assistant with the `family_hub.print` service. This integration downloads the document from Family Hub with a one-time token, sends it to the printer with IPP `Print-Job`, watches the job and reports the result back to Family Hub.

### Installation (HACS)

1. HACS → top-right menu → **Custom repositories** → repository `https://github.com/kelessal/ha-family-hub`, type **Integration**.
2. Download **Family Hub** in HACS and restart Home Assistant.
3. **Settings → Devices & services → Add integration → Family Hub**.
   - **Family Hub address**: defaults to `https://home-ai-center.com`. A print job is accepted only if its download and result addresses have the same origin (scheme, host, port).
   - **Printer address** (optional): an `ipp://` or `ipps://` address, e.g. `ipp://192.168.1.10:631/printers/office` for a CUPS queue.
4. Printers announced with `_ipp._tcp` or `_ipps._tcp` are offered under **Discovered**; **Add** puts them in the Family Hub entry.
5. Use the integration's **Configure** menu to add or remove printers and to change the address.

Manual installation: copy `custom_components/family_hub` into Home Assistant's `config/custom_components/`.

Requires Home Assistant 2026.10 or newer. It shares the IPP library `aioipp` with the core IPP integration and does not install its own version (0.19.3 or newer).

### Printer entities

One `sensor` entity per printer. Its state is IPP `printer-state`: `idle`, `printing`, `stopped`; unavailable when the printer does not answer. Read every minute.

| Attribute | Meaning |
|---|---|
| `family_hub_printer` | Always `true`; Family Hub finds printers by it |
| `color` | Whether the printer prints in color (`color-supported`) |
| `sides` | Supported sides (`sides-supported`), e.g. `one-sided`, `two-sided-long-edge` |
| `media` | Supported paper (`media-supported`, at most 40) |
| `document_format_supported` | Document formats it accepts |
| `uri` | The printer's IPP address |
| `message` | The printer's state message |

### Service: `family_hub.print`

Family Hub calls it itself; there is no need to call it by hand.

| Field | Required | Description |
|---|---|---|
| `printer` | yes | The printer's sensor entity (`sensor.…`) |
| `job_id` | yes | The Family Hub job id |
| `url` | yes | Where to download the document (`…/api/print/jobs/<id>/file`) |
| `result_url` | yes | Where to post the result (`…/api/print/jobs/<id>/result`) |
| `token` | yes | The job's one-time token |
| `document_name` | no | Job name on the printer |
| `content_type` | yes | `application/pdf`, `image/jpeg`, `image/png` |
| `copies` | no | 1–20, default 1 |
| `sides` | no | `one-sided`, `two-sided-long-edge`, `two-sided-short-edge` |
| `color_mode` | no | `auto`, `color`, `monochrome` |
| `media` | no | IPP media name, e.g. `iso_a4_210x297mm` |

Flow:

1. If `url` or `result_url` is not on the configured Family Hub origin, the call fails (against SSRF). An unknown printer fails too. Otherwise the service returns at once and the job runs in the background.
2. The printer is reached (`Get-Printer-Attributes`).
3. The document is downloaded with `GET url` and `Authorization: Bearer <token>`: 60 s timeout, at most 50 MB, redirects are not followed.
4. It is sent with IPP `Print-Job`. `sides`, `color_mode` and `media` the printer does not support are left out.
5. The job is watched with `Get-Job-Attributes` every 5 s for at most 10 minutes.
6. Every state is posted to `result_url` with the same Bearer token:

   ```json
   {"status": "printing" | "printed" | "failed", "message": "…", "printer_job": "123"}
   ```

   `message` only on failure (at most 500 characters), `printer_job` is the printer's job number when known. The same content is fired as the Home Assistant event `family_hub_print_result` (with `job_id` and `printer`).

The token and the document are never logged. Note: Home Assistant may record service calls as events; the token is valid for 10 minutes and only once, so such a record is useless afterwards.

### License

MIT
