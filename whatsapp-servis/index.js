const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const axios = require('axios');
const express = require('express');
const fs = require('fs');
const path = require('path');
const { execFile } = require('child_process');
const crypto = require('crypto');

const BUBBLE_CHAT_URL = 'http://127.0.0.1:8768/api/chat';
const BUBBLE_ZAMAN_ASIMI = 75000; // Python tarafı 60sn'de pes ediyor, biz biraz daha bekleriz
// Kendi @lid kimliğin: ortam değişkeni (WHATSAPP_KENDI_LID) ya da bağlanınca client.info'dan okunur.
function kendiLid() {
  if (process.env.WHATSAPP_KENDI_LID) return process.env.WHATSAPP_KENDI_LID;
  try { return (client.info && client.info.lid && client.info.lid._serialized) || null; } catch (_) { return null; }
}
const BOT_ISARETI = '\u200B';
const SEND_SERVER_PORT = 8766;
const PRINT_LINK = process.env.YAZDIRMA_LINKI || ''; // boşsa yazdırma yanıtı kapalı
const GECMIS_DOSYA = path.join(__dirname, 'gecmis.json');
const ARSIV_DIZINI = path.join(__dirname, 'arsiv'); // her sohbet/grup için AYRI dosya
const MAKS_MESAJ_PER_SOHBET = 20000;

// ================= SES NOTLARI (whisper.cpp) =================
const NOTLAR_DOSYA = path.join(__dirname, 'notlar.json');
const SES_NOTLARI_DIZINI = path.join(__dirname, 'ses_notlari');
// whisper.cpp kurulum yoluna göre gerekirse bu iki değişkeni değiştir
// (ya da systemd servis dosyasında Environment= ile override et)
const WHISPER_BIN = process.env.WHISPER_BIN || path.join(process.env.HOME, 'whisper.cpp', 'build', 'bin', 'whisper-cli');
const WHISPER_MODEL = process.env.WHISPER_MODEL || path.join(process.env.HOME, 'whisper.cpp', 'models', 'ggml-medium.bin');

if (!fs.existsSync(SES_NOTLARI_DIZINI)) {
  fs.mkdirSync(SES_NOTLARI_DIZINI, { recursive: true });
}

const client = new Client({
  authStrategy: new LocalAuth({ dataPath: './session' }),
                          puppeteer: { args: ['--no-sandbox', '--disable-setuid-sandbox'] },
                          // getChats()/getContacts()'i "Cannot read properties of undefined
                          // (reading 'getChats')" ile kıran bilinen Store hatasının kök nedeni
                          // genelde whatsapp-web.js'nin beklediği WhatsApp Web sürümüyle
                          // WhatsApp'ın sunduğu güncel sürümün uyuşmaması. Topluluğun test edip
                          // doğruladığı sabit bir sürüme pinlemek standart çözüm:
                          webVersionCache: {
                            type: 'remote',
                            remotePath: 'https://raw.githubusercontent.com/wppconnect-team/wa-version/main/html/2.2412.54.html',
                          },
});

client.on('qr', (qr) => {
  console.log('QR kodu telefonundaki WhatsApp > Bağlı Cihazlar ile okut:');
  qrcode.generate(qr, { small: true });
});

client.on('ready', () => {
  console.log('Bağlantı hazır, mesajlar dinleniyor...');
  console.log(`WhatsApp gönderme sunucusu: http://127.0.0.1:${SEND_SERVER_PORT}/send`);
});

// ================= KENDİ GEÇMİŞ VERİTABANIMIZ (sohbet başına AYRI dosya) =================
// arsiv/<Sohbet adı>__<kısa kod>.json  ->  { jid, isim, grup, sonOkunan, mesajlar: [...] }
//   mesaj: { id, kimden, metin, zaman, fromMe, tip }  (grupta kimden = mesajı yazan kişi)
// Python tarafı (yetenekler/whatsapp) bu dosyaları DOĞRUDAN okur - köprü kapalıyken de çalışır.
let gecmis = {}; // { jid: { isim, grup, dosya, sonOkunan: epoch_saniye, mesajlar: [...] } }
const isimCache = new Map();
const idSetleri = new Map();      // jid -> Set(mesaj id'leri): aynı mesaj iki kez kaydedilmesin
const kirliSohbetler = new Set(); // diske yazılması gereken sohbetler
const ARSIVE_GIRMEYENLER = ['status@broadcast'];
const SISTEM_MESAJ_TIPLERI = new Set(['e2e_notification', 'notification_template', 'gp2', 'protocol', 'call_log']);
const MEDYA_ETIKETLERI = {
  image: 'görsel', video: 'video', document: 'belge', audio: 'ses', ptt: 'ses kaydı', sticker: 'çıkartma',
  location: 'konum', vcard: 'kişi kartı', multi_vcard: 'kişi kartı', poll_creation: 'anket', revoked: 'silinmiş mesaj',
};

function dosyaAdiUret(jid, isim) {
  const temiz = (isim || 'sohbet').replace(/[\\/:*?"<>|#^\[\]\n\r\t]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 50) || 'sohbet';
  const kisa = crypto.createHash('sha1').update(jid).digest('hex').slice(0, 6);
  return `${temiz}__${kisa}.json`;
}

function idSeti(jid) {
  let set = idSetleri.get(jid);
  if (!set) {
    set = new Set(gecmis[jid].mesajlar.map(m => m.id));
    idSetleri.set(jid, set);
  }
  return set;
}

function arsivSohbetYaz(jid) {
  const veri = gecmis[jid];
  if (!veri) return;
  const yol = path.join(ARSIV_DIZINI, veri.dosya);
  fs.writeFileSync(yol + '.tmp', JSON.stringify({ jid, ...veri }));
  fs.renameSync(yol + '.tmp', yol); // atomik: yazarken çökme dosyayı yarım bırakamaz
}

function eskiGecmisiTasi() {
  // gecmis.json (tek dosya, sohbet başına 300 mesaj sınırı) -> arsiv/ altında sohbet başına dosya
  try {
    const eski = JSON.parse(fs.readFileSync(GECMIS_DOSYA, 'utf-8'));
    for (const [jid, veri] of Object.entries(eski)) {
      const grup = jid.endsWith('@g.us');
      gecmis[jid] = {
        isim: veri.isim || jid, grup, dosya: dosyaAdiUret(jid, veri.isim), sonOkunan: veri.sonOkunan || 0,
        mesajlar: (veri.mesajlar || []).map((m, i) => ({
          id: `eski-${m.zaman}-${i}`, kimden: m.kimden, metin: m.metin || '', zaman: m.zaman,
          fromMe: !!m.fromMe, tip: 'chat',
        })),
      };
      arsivSohbetYaz(jid);
    }
    fs.renameSync(GECMIS_DOSYA, GECMIS_DOSYA + '.eski'); // silmiyoruz, yedek olarak kalsın
    console.log(`Eski geçmiş taşındı: ${Object.keys(gecmis).length} sohbet -> ${ARSIV_DIZINI} (gecmis.json.eski olarak yedeklendi)`);
  } catch (err) {
    console.error('Eski geçmiş taşınamadı (gecmis.json olduğu gibi duruyor):', err.message);
  }
}

function gecmisYukle() {
  gecmis = {};
  try { fs.mkdirSync(ARSIV_DIZINI, { recursive: true }); } catch (_) {}
  let dosyalar = [];
  try { dosyalar = fs.readdirSync(ARSIV_DIZINI).filter(f => f.endsWith('.json')); } catch (_) {}
  for (const f of dosyalar) {
    try {
      const { jid, ...veri } = JSON.parse(fs.readFileSync(path.join(ARSIV_DIZINI, f), 'utf-8'));
      if (!jid || !Array.isArray(veri.mesajlar)) continue;
      gecmis[jid] = { ...veri, dosya: f };
    } catch (err) {
      console.error('Arşiv dosyası okunamadı:', f, err.message);
      // bozuk dosyayı EZME: yedeğe al
      try { fs.renameSync(path.join(ARSIV_DIZINI, f), path.join(ARSIV_DIZINI, f + '.bozuk-' + Date.now())); } catch (_) {}
    }
  }
  if (dosyalar.length === 0 && fs.existsSync(GECMIS_DOSYA)) eskiGecmisiTasi();
}

let kaydetZamanlayici = null;
function gecmisKaydet(jid) {
  // jid verilirse sadece o sohbet, verilmezse hepsi diske yazılır (2 sn bekletilip birleştirilir)
  if (jid) kirliSohbetler.add(jid); else Object.keys(gecmis).forEach(j => kirliSohbetler.add(j));
  clearTimeout(kaydetZamanlayici);
  kaydetZamanlayici = setTimeout(arsivBosalt, 2000);
}

function arsivBosalt() {
  for (const jid of [...kirliSohbetler]) {
    try {
      arsivSohbetYaz(jid);
      kirliSohbetler.delete(jid);
    } catch (err) {
      console.error('Arşiv yazma hatası:', jid, err.message);
    }
  }
}
for (const sinyal of ['SIGINT', 'SIGTERM']) {
  process.on(sinyal, () => { try { arsivBosalt(); } catch (_) {} process.exit(0); });
}

async function isimBul(jid) {
  if (isimCache.has(jid)) return isimCache.get(jid);
  try {
    const contact = await client.getContactById(jid);
    const isim = contact.name || contact.pushname || jid;
    isimCache.set(jid, isim);
    return isim;
  } catch (err) {
    return jid;
  }
}

async function sohbetAdiBul(msg, jid) {
  if (isimCache.has(jid)) return isimCache.get(jid);
  if (jid.endsWith('@g.us')) {
    try {
      const chat = await msg.getChat();
      if (chat && chat.name) { isimCache.set(jid, chat.name); return chat.name; }
    } catch (_) {}
  }
  return isimBul(jid);
}

function mesajMetni(msg) {
  const tip = msg.type || 'chat';
  const d = msg._data || {};
  const etiket = MEDYA_ETIKETLERI[tip];
  if (!etiket) return msg.body || '';
  // medya mesajlarında body bazen base64 önizlemedir - sadece etiket + dosya adı + açıklama alınır
  const dosya = tip === 'document' ? (d.filename || '') : '';
  const aciklama = d.caption || '';
  return `[${etiket}${dosya ? ': ' + dosya : ''}]${aciklama ? ' ' + aciklama : ''}`;
}

async function mesajKaydiOlustur(msg, sohbetIsmi, grup) {
  let kimden = 'ben';
  if (!msg.fromMe) {
    kimden = sohbetIsmi;
    if (grup) {
      const yazar = msg.author || (msg._data && msg._data.author);
      const yazarJid = yazar && (typeof yazar === 'string' ? yazar : yazar._serialized);
      kimden = (msg._data && msg._data.notifyName) || (yazarJid ? await isimBul(yazarJid) : '?');
    }
  }
  return {
    id: (msg.id && msg.id._serialized) || `${msg.timestamp}-${crypto.randomBytes(3).toString('hex')}`,
    kimden, metin: mesajMetni(msg), zaman: msg.timestamp, fromMe: !!msg.fromMe, tip: msg.type || 'chat',
  };
}

const eskiSayaclari = new Map(); // jid -> gecmis.json'dan taşınmış ("eski-" id'li) mesaj sayısı

function eskiSayisi(jid) {
  if (!eskiSayaclari.has(jid)) {
    eskiSayaclari.set(jid, gecmis[jid].mesajlar.filter(m => typeof m.id === 'string' && m.id.startsWith('eski-')).length);
  }
  return eskiSayaclari.get(jid);
}

// Döner: true = yeni mesaj eklendi, 'guncellendi' = taşınmış eski kaydın zengin hali (yazarlı, gerçek id'li)
// onun yerine geçti (tekrar oluşmaz), false = zaten vardı
function sohbeteEkle(jid, kayit) {
  const sohbet = gecmis[jid];
  const idler = idSeti(jid);
  if (idler.has(kayit.id)) return false;
  if (eskiSayisi(jid) > 0) {
    const i = sohbet.mesajlar.findIndex(m => typeof m.id === 'string' && m.id.startsWith('eski-')
      && m.zaman === kayit.zaman && m.metin === kayit.metin && m.fromMe === kayit.fromMe);
    if (i !== -1) {
      idler.delete(sohbet.mesajlar[i].id);
      sohbet.mesajlar[i] = kayit;
      idler.add(kayit.id);
      eskiSayaclari.set(jid, eskiSayisi(jid) - 1);
      return 'guncellendi';
    }
  }
  sohbet.mesajlar.push(kayit);
  idler.add(kayit.id);
  if (sohbet.mesajlar.length > MAKS_MESAJ_PER_SOHBET) {
    sohbet.mesajlar = sohbet.mesajlar.slice(-MAKS_MESAJ_PER_SOHBET);
    idSetleri.delete(jid);
    eskiSayaclari.delete(jid);
  }
  return true;
}

async function mesajiKaydet(msg) {
  const digerTarafJid = msg.fromMe ? msg.to : msg.from;
  if (!digerTarafJid || ARSIVE_GIRMEYENLER.includes(digerTarafJid) || digerTarafJid.endsWith('@newsletter')) return;
  if (SISTEM_MESAJ_TIPLERI.has(msg.type)) return;
  const benim = client.info && client.info.wid ? client.info.wid._serialized : null;
  if (digerTarafJid === benim || (kendiLid() && digerTarafJid === kendiLid())) return; // kendine yazdığın komutlar arşive girmez

  const isim = await sohbetAdiBul(msg, digerTarafJid);
  const grup = digerTarafJid.endsWith('@g.us');
  if (!gecmis[digerTarafJid]) {
    // ilk mesajın kendisi de okunmamış sayılsın diye 1 sn geriden başla
    gecmis[digerTarafJid] = { isim, grup, dosya: dosyaAdiUret(digerTarafJid, isim),
                              sonOkunan: (msg.timestamp || Date.now() / 1000) - 1, mesajlar: [] };
  }
  gecmis[digerTarafJid].isim = isim;
  gecmis[digerTarafJid].grup = grup;
  const kayit = await mesajKaydiOlustur(msg, isim, grup);
  if (sohbeteEkle(digerTarafJid, kayit)) gecmisKaydet(digerTarafJid);
}

// ---- Geçmişi telefondan geri çek (elle tetiklenir: POST /yedekle) ----
const yedekDurum = { calisiyor: false, islenen: 0, toplam: 0, eklenen: 0, guncellenen: 0, hata: null, bitis: null };
async function gecmisiCek(sohbetBasina) {
  Object.assign(yedekDurum, { calisiyor: true, islenen: 0, toplam: 0, eklenen: 0, guncellenen: 0, hata: null, bitis: null });
  try {
    const benim = client.info && client.info.wid ? client.info.wid._serialized : null;
    let sohbetler = [];
    try {
      sohbetler = await client.getChats();
    } catch (err) {
      console.error('getChats başarısız, bilinen sohbetlerle devam ediliyor:', err.message);
      for (const jid of Object.keys(gecmis)) { try { sohbetler.push(await client.getChatById(jid)); } catch (_) {} }
    }
    sohbetler = sohbetler.filter(c => {
      const j = c.id && c.id._serialized;
      return j && !ARSIVE_GIRMEYENLER.includes(j) && !j.endsWith('@newsletter') && j !== benim && j !== kendiLid();
    });
    yedekDurum.toplam = sohbetler.length;
    for (const chat of sohbetler) {
      const jid = chat.id._serialized;
      try {
        const mesajlar = await chat.fetchMessages({ limit: sohbetBasina });
        const grup = jid.endsWith('@g.us');
        const isim = chat.name || await isimBul(jid);
        if (!gecmis[jid]) {
          // telefondan çekilen eski mesajlar "okunmamış" listesini doldurmasın
          gecmis[jid] = { isim, grup, dosya: dosyaAdiUret(jid, isim), sonOkunan: Date.now() / 1000, mesajlar: [] };
        }
        gecmis[jid].isim = isim;
        gecmis[jid].grup = grup;
        for (const m of mesajlar) {
          if (SISTEM_MESAJ_TIPLERI.has(m.type)) continue;
          const sonuc = sohbeteEkle(jid, await mesajKaydiOlustur(m, isim, grup));
          if (sonuc === true) yedekDurum.eklenen++;
          else if (sonuc === 'guncellendi') yedekDurum.guncellenen++;
        }
        gecmis[jid].mesajlar.sort((a, b) => a.zaman - b.zaman);
        gecmisKaydet(jid);
      } catch (err) {
        console.error('Geçmiş çekilemedi:', jid, err.message);
      }
      yedekDurum.islenen++;
      await new Promise(r => setTimeout(r, 300)); // WhatsApp Web'i yormayalım
    }
  } catch (err) {
    yedekDurum.hata = err.message;
  }
  yedekDurum.calisiyor = false;
  yedekDurum.bitis = Date.now();
  console.log(`Geçmiş çekme bitti: ${yedekDurum.islenen}/${yedekDurum.toplam} sohbet, ${yedekDurum.eklenen} yeni mesaj, ${yedekDurum.guncellenen} eski kayıt yazar bilgisiyle güncellendi.`);
}

function jidBulIsimden(isimAranan) {
  const aranan = isimAranan.toLowerCase().trim();
  const girdiler = Object.entries(gecmis);

  const skorla = ([jid, veri]) => {
    const ad = (veri.isim || '').toLowerCase().trim();
    if (ad === aranan) return 100;
    if (ad.startsWith(aranan)) return 80;
    if (ad.includes(aranan)) return 50;
    // Türkçe çekim ekleri için tersten kontrol: LLM "ensara", "ensarla" gibi
    // ekli bir isim çıkarmış olabilir - kayıtlı ismin (ad) aranan terimin
    // BAŞINDA olup olmadığına bak (en az 3 karakter, çok kısa yanlış
    // eşleşmeleri önlemek için).
    if (ad.length >= 3 && aranan.startsWith(ad)) return 40;
    return -1;
  };

  const eslesenler = girdiler
  .map(([jid, veri]) => ({ jid, veri, skor: skorla([jid, veri]) }))
  .filter(x => x.skor >= 0)
  .sort((a, b) => b.skor - a.skor);

  if (eslesenler.length === 0) return null;
  return eslesenler[0].jid;
}

gecmisYukle();

// ================= SES NOTLARI: yükle/kaydet/işle =================
let notlar = []; // [{ id, zaman, sesDosyasi, metin }]

function notlarYukle() {
  try {
    if (fs.existsSync(NOTLAR_DOSYA)) {
      notlar = JSON.parse(fs.readFileSync(NOTLAR_DOSYA, 'utf-8'));
    }
  } catch (err) {
    console.error('Notlar yükleme hatası:', err.message);
    notlar = [];
  }
}

function notlarKaydet() {
  fs.writeFile(NOTLAR_DOSYA, JSON.stringify(notlar, null, 2), (err) => {
    if (err) console.error('Notlar kaydetme hatası:', err.message);
  });
}

function execFileP(cmd, args) {
  return new Promise((resolve, reject) => {
    execFile(cmd, args, { maxBuffer: 1024 * 1024 * 50 }, (err, stdout, stderr) => {
      if (err) {
        const ham = (stderr || err.message || '').toString();
        const temiz = ham.replace(/\r/g, '\n').split('\n').map(s => s.trim()).filter(Boolean).slice(-8).join(' | ');
        return reject(new Error(temiz || 'bilinmeyen hata'));
      }
      resolve(stdout);
    });
  });
}

// Not: hız önemli değil, doğruluk önemli -> model olarak medium/large-v3 seçilebilir (WHISPER_MODEL ile)
async function sesiYaziyaCevir(hamSesYolu, wavYolu) {
  await execFileP('ffmpeg', ['-y', '-loglevel', 'error', '-i', hamSesYolu, '-ar', '16000', '-ac', '1', wavYolu]);

  const ciktiTemel = wavYolu.replace(/\.wav$/, '');
  await execFileP(WHISPER_BIN, [
    '-m', WHISPER_MODEL,
    '-f', wavYolu,
    '-l', 'tr',
    '-otxt',
    '-of', ciktiTemel,
  ]);

  const txtYolu = ciktiTemel + '.txt';
  const metin = fs.readFileSync(txtYolu, 'utf-8').trim();

  try { fs.unlinkSync(wavYolu); } catch (_) {}
  try { fs.unlinkSync(txtYolu); } catch (_) {}

  return metin;
}

async function sesKaydiIsle(msg, benimJid) {
  try {
    const media = await msg.downloadMedia();
    if (!media) throw new Error('medya indirilemedi');

    const zamanDamgasi = Date.now();
    const uzanti = (media.mimetype || '').includes('ogg') ? 'ogg' : 'm4a';
    const hamYol = path.join(SES_NOTLARI_DIZINI, `${zamanDamgasi}.${uzanti}`);
    const wavYol = path.join(SES_NOTLARI_DIZINI, `${zamanDamgasi}.wav`);

    fs.writeFileSync(hamYol, Buffer.from(media.data, 'base64'));

    await client.sendMessage(benimJid, BOT_ISARETI + 'Ses kaydı alındı, yazıya çevriliyor (uzun kayıtlarda biraz sürebilir)...');

    const metin = await sesiYaziyaCevir(hamYol, wavYol);

    notlar.push({
      id: zamanDamgasi,
      zaman: zamanDamgasi,
      sesDosyasi: hamYol,
      metin,
    });
    notlarKaydet();

    await client.sendMessage(benimJid, BOT_ISARETI + `Not kaydedildi:\n"${metin}"`);
  } catch (err) {
    console.error('Ses işleme hatası:', err.message);
    await client.sendMessage(benimJid, BOT_ISARETI + `Ses kaydı işlenemedi: ${err.message}`);
  }
}

notlarYukle();

// ================= mevcut yardımcı fonksiyonlar =================

async function kisiyeGoreSohbetBul(isim) {
  const contacts = await client.getContacts();
  const aranan = isim.toLowerCase().trim();

  const adaylar = contacts.filter(c => {
    if (c.isGroup) return false;
    const ad = (c.name || c.pushname || '').toLowerCase().trim();
    return ad.length > 0;
  });

  const skorla = (c) => {
    const ad = (c.name || c.pushname || '').toLowerCase().trim();
    let skor = 0;
    if (ad === aranan) skor = 100;
    else if (ad.startsWith(aranan)) skor = 80;
    else if (ad.includes(aranan)) skor = 50;
    else return -1;
    if (c.isMyContact) skor += 20;
    if (c.id._serialized.endsWith('@c.us')) skor += 10;
    return skor;
  };

  let eslesenler = adaylar
  .map(c => ({ c, skor: skorla(c) }))
  .filter(x => x.skor >= 0)
  .sort((a, b) => b.skor - a.skor);

  const gorulenIsimler = new Set();
  eslesenler = eslesenler.filter(x => {
    const ad = (x.c.name || x.c.pushname || '').toLowerCase().trim();
    if (gorulenIsimler.has(ad)) return false;
    gorulenIsimler.add(ad);
    return true;
  });

  if (eslesenler.length === 0) return { jid: null, adaylar: [] };

  if (eslesenler.length > 1 && eslesenler[0].skor - eslesenler[1].skor < 20) {
    const isimler = eslesenler.slice(0, 5).map(x => x.c.name || x.c.pushname);
    return { jid: null, adaylar: isimler };
  }

  return { jid: eslesenler[0].c.id._serialized, adaylar: [] };
}

// Gelen özel mesajda yazdırma isteği var mı? Eskiden LLM'e soruluyordu (port 8765) -
// ama 8765 artık HTTP değil, hologram soket sunucusu: istek cevapsız kalıp asılıyor,
// üstüne hologram bağlantısını da koparıyordu. Basit anahtar kelime kontrolü: LLM
// çağrısı yok, gecikme yok.
const YAZDIRMA_DESENI = /yazd[ıi]r|yaz[ıi]c[ıi]|çıktı\s*al|cikti\s*al|çıktısını\s*al|\bprint(er)?\b/i;
function yazdirmaNiyetiVarMi(text) {
  return YAZDIRMA_DESENI.test(text || '');
}

client.on('message_create', async (msg) => {
  if (msg.from === 'status@broadcast' || msg.to === 'status@broadcast') return;

  mesajiKaydet(msg).catch(err => console.error('mesajiKaydet hatası:', err.message));

  const benimJid = client.info.wid._serialized;
  const kendineMi = msg.from === benimJid && (msg.to === benimJid || (kendiLid() && msg.to === kendiLid()));

  console.log('DEBUG from:', msg.from, '| to:', msg.to, '| benimJid:', benimJid, '| fromMe:', msg.fromMe, '| kendineMi:', kendineMi);

  if (kendineMi && msg.fromMe) {
    if (msg.body && msg.body.startsWith(BOT_ISARETI)) return;

    if (msg.hasMedia && (msg.type === 'ptt' || msg.type === 'audio')) {
      await sesKaydiIsle(msg, benimJid);
      return;
    }

    console.log('KOMUT ->', msg.body);

    try {
      const res = await axios.post(BUBBLE_CHAT_URL, { message: msg.body }, { timeout: BUBBLE_ZAMAN_ASIMI });
      const cevap = res.data.reply || '(cevap alınamadı)';
      await client.sendMessage(benimJid, BOT_ISARETI + cevap);
    } catch (err) {
      console.error('Bubble bağlantı hatası:', err.message);
      try {
        await client.sendMessage(benimJid, BOT_ISARETI + "Bubble'a ulaşamadım (çalışıyor mu?).");
      } catch (_) {}
    }
    return;
  }

  const grupMu = msg.from.endsWith('@g.us');
  if (!msg.fromMe && !grupMu && msg.body && msg.body.trim().length > 0) {
    const niyetVar = yazdirmaNiyetiVarMi(msg.body);
    if (niyetVar && PRINT_LINK) {
      await client.sendMessage(msg.from, `Merhaba! Yazdırmak istediğin dosyayı şu adresten yükleyebilirsin: ${PRINT_LINK}`);
    }
  }

  const yon = msg.fromMe ? 'BEN ->' : `<- ${msg.from}`;
  console.log(`${yon} : ${msg.body}`);
});

const app = express();
app.use(express.json());

app.post('/send', async (req, res) => {
  const { kisi, mesaj } = req.body || {};
  if (!kisi || !mesaj) {
    return res.status(400).json({ ok: false, hata: 'kisi ve mesaj zorunlu' });
  }

  // Önce kendi yerel geçmişimizden (gecmis.json) ara - client.getContacts()
  // whatsapp-web.js'in bilinen upstream Store hatası yüzünden çoğu zaman
  // "Cannot read properties of undefined (reading 'getContacts')" ile
  // patlıyor (bkz. /unread ve /gecmis'i de kıran aynı issue #201845).
  // Yerel geçmişte daha önce mesajlaşılmış biri varsa bu yol hem daha
  // hızlı hem güvenilir.
  let hedefJid = jidBulIsimden(kisi);

  // Yerel geçmişte yoksa (hiç mesajlaşılmamış yeni bir kişi olabilir),
  // canlı kişi listesine düşmeyi dene - ama bu çağrı patlayabilir,
  // patlarsa kullanıcıya "bulunamadı" de, sunucuyu çökertme.
  if (!hedefJid) {
    try {
      const { jid, adaylar } = await kisiyeGoreSohbetBul(kisi);
      if (!jid) {
        return res.status(404).json({ ok: false, hata: `"${kisi}" bulunamadı`, adaylar });
      }
      hedefJid = jid;
    } catch (err) {
      return res.status(404).json({
        ok: false,
        hata: `"${kisi}" yerel geçmişte yok ve canlı kişi listesi şu an okunamıyor (whatsapp-web.js Store hatası). Bu kişiyle daha önce hiç yazışılmamışsa, önce telefondan bir mesaj gönder/al ki yerel geçmişe düşsün.`,
      });
    }
  }

  try {
    await client.sendMessage(hedefJid, mesaj);
    res.json({ ok: true });
  } catch (err) {
    res.status(500).json({ ok: false, hata: err.message });
  }
});

// Okunmamış sayısı SADECE Bubble'ın kendi kaydından hesaplanır: sonOkunan'dan sonra
// gelen, bana ait olmayan mesajlar. WhatsApp'ın kendi unreadCount'una artık bakılmıyor -
// "okundu yap" yalnızca Bubble tarafında işaretlediği (WhatsApp'a mavi tik gitmediği)
// için iki kaynak karışınca sayı hiç sıfırlanmıyordu. Gruplar ve kanallar bu listeye girmez.
function okunmamislariHesapla() {
  return Object.entries(gecmis)
    .filter(([jid]) => !jid.endsWith('@g.us') && !jid.endsWith('@newsletter') && jid !== 'status@broadcast')
    .map(([jid, veri]) => {
      const yeni = veri.mesajlar.filter(m => !m.fromMe && m.zaman > (veri.sonOkunan || 0));
      return {
        isim: veri.isim,
        sayi: yeni.length,
        sonMesaj: yeni.length ? yeni[yeni.length - 1].metin : '',
      };
    })
    .filter(x => x.sayi > 0)
    .sort((a, b) => b.sayi - a.sayi);
}

function sohbetiOkunduYap(jid) {
  const veri = gecmis[jid];
  const sonMesajZamani = veri.mesajlar.length ? veri.mesajlar[veri.mesajlar.length - 1].zaman : 0;
  // saat farkı olsa bile son mesajı kesin kapsasın
  veri.sonOkunan = Math.max(Date.now() / 1000, sonMesajZamani);
}

app.get('/unread', (req, res) => {
  res.json({ ok: true, okunmamislar: okunmamislariHesapla() });
});

app.post('/okundu-hepsi', (req, res) => {
  const jidler = Object.keys(gecmis);
  jidler.forEach(sohbetiOkunduYap);
  gecmisKaydet();
  console.log('/okundu-hepsi:', jidler.length, 'sohbet okundu yapıldı');
  res.json({ ok: true, sayi: jidler.length });
});

app.post('/okundu/:isim', (req, res) => {
  const jid = jidBulIsimden(req.params.isim);
  console.log('/okundu:', req.params.isim, '->', jid ? gecmis[jid].isim : 'BULUNAMADI');
  if (!jid) return res.status(404).json({ ok: false, hata: `"${req.params.isim}" bulunamadı` });
  sohbetiOkunduYap(jid);
  gecmisKaydet(jid);
  res.json({ ok: true, isim: gecmis[jid].isim });
});

app.get('/gecmis/:isim', (req, res) => {
  const jid = jidBulIsimden(req.params.isim);
  if (!jid) return res.status(404).json({ ok: false, hata: `"${req.params.isim}" bulunamadı` });
  const adet = parseInt(req.query.adet) || 20;
  const tumMesajlar = gecmis[jid].mesajlar;
  res.json({
    ok: true,
    isim: gecmis[jid].isim,
    mesajlar: tumMesajlar.slice(-adet),
  });
});

app.get('/ara', (req, res) => {
  const kelime = (req.query.kelime || '').toLowerCase().trim();
  if (!kelime) return res.status(400).json({ ok: false, hata: 'kelime parametresi zorunlu' });

  const sonuclar = [];
  for (const [jid, veri] of Object.entries(gecmis)) {
    for (const m of veri.mesajlar) {
      if ((m.metin || '').toLowerCase().includes(kelime)) {
        sonuclar.push({ isim: veri.isim, kimden: m.kimden, metin: m.metin, zaman: m.zaman });
      }
    }
  }
  sonuclar.sort((a, b) => b.zaman - a.zaman);
  res.json({ ok: true, sonuclar: sonuclar.slice(0, 50) });
});

app.post('/yedekle', (req, res) => {
  if (yedekDurum.calisiyor) return res.json({ ok: false, hata: 'Geçmiş çekme zaten sürüyor.' });
  const adet = Math.min(Math.max(parseInt(req.body && req.body.adet) || 400, 20), 2000);
  gecmisiCek(adet).catch(err => console.error('gecmisiCek hatası:', err.message));
  res.json({ ok: true, adet });
});

app.get('/yedekle/durum', (req, res) => res.json({ ok: true, ...yedekDurum }));

app.get('/arsiv/liste', (req, res) => {
  const liste = Object.entries(gecmis).map(([jid, v]) => ({
    jid, isim: v.isim, grup: !!v.grup, dosya: v.dosya, adet: v.mesajlar.length,
    son: v.mesajlar.length ? v.mesajlar[v.mesajlar.length - 1].zaman : null,
  })).sort((a, b) => (b.son || 0) - (a.son || 0));
  res.json({ ok: true, sohbetler: liste });
});

app.listen(SEND_SERVER_PORT, '127.0.0.1');

client.initialize();
