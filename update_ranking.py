import json, os, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

HANDLE = "@woleskeun"
WIB = timezone(timedelta(hours=7))


def api(path, **params):
    params["key"] = os.environ["YOUTUBE_API_KEY"]
    url = f"https://www.googleapis.com/youtube/v3/{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def pages(path, **params):
    while True:
        res = api(path, maxResults=100 if path == "commentThreads" else 50, **params)
        yield res.get("items", [])
        if not res.get("nextPageToken"):
            return
        params["pageToken"] = res["nextPageToken"]


def waktu(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def daftar_video(playlist, sejak):
    hasil = []
    for items in pages("playlistItems", part="contentDetails", playlistId=playlist):
        tanggal = []
        for it in items:
            d = it["contentDetails"]
            if "videoPublishedAt" in d:
                t = waktu(d["videoPublishedAt"])
                tanggal.append(t)
                if t >= sejak:
                    hasil.append((d["videoId"], t))
        if tanggal and max(tanggal) < sejak:
            break
    return hasil


def komentar_24jam(video, upload, pemilik):
    """Komentar utama pertama tiap orang dalam 24 jam. None jika komentar dimatikan."""
    pertama = {}
    try:
        for items in pages("commentThreads", part="snippet", videoId=video,
                           order="time", textFormat="plainText"):
            for it in items:
                s = it["snippet"]["topLevelComment"]["snippet"]
                uid = s.get("authorChannelId", {}).get("value")
                t = waktu(s["publishedAt"])
                if not uid or uid == pemilik or t > upload + timedelta(hours=24):
                    continue
                if uid not in pertama or t < pertama[uid][0]:
                    pertama[uid] = (t, s["authorDisplayName"], s.get("authorProfileImageUrl", ""))
    except urllib.error.HTTPError as e:
        if e.code == 403 and b"commentsDisabled" in e.read():
            return None
        raise
    return sorted((t, uid, nama, foto) for uid, (t, nama, foto) in pertama.items())


def hitung(videos, pemilik, selesai):
    orang, jumlah = {}, 0
    for video, upload in videos:
        daftar = komentar_24jam(video, upload, pemilik)
        if daftar is None:
            continue
        jumlah += 1
        for i, (t, uid, nama, foto) in enumerate(daftar):
            p = orang.setdefault(uid, {"id": uid, "nama": nama, "foto": foto, "poin": 0, "video": 0, "jeda": 0, "bonus": False})
            p["nama"], p["foto"] = nama, foto or p["foto"]
            p["poin"] += 10 if i == 0 else 7 if i < 3 else 5
            p["video"] += 1
            p["jeda"] += (t - upload).total_seconds()
    # Bonus hanya setelah bulan berakhir, minimal 2 video
    if selesai and jumlah >= 2:
        for p in orang.values():
            if p["video"] == jumlah:
                p["poin"] += 10
                p["bonus"] = True
    urut = sorted(orang.values(), key=lambda p: (-p["poin"], -p["video"], p["jeda"] / p["video"]))
    return {"jumlah_video": jumlah,
            "peringkat": [{k: p[k] for k in ("id", "nama", "foto", "poin", "video", "bonus")} for p in urut[:50]]}


def main():
    kanal = api("channels", part="contentDetails,snippet,brandingSettings", forHandle=HANDLE)["items"][0]
    playlist = kanal["contentDetails"]["relatedPlaylists"]["uploads"]

    sekarang = datetime.now(WIB)
    awal_ini = sekarang.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    awal_lalu = (awal_ini - timedelta(days=1)).replace(day=1)
    videos = daftar_video(playlist, awal_lalu)

    hasil = {"kanal": {
        "nama": kanal["snippet"]["title"],
        "logo": next((kanal["snippet"]["thumbnails"][k]["url"] for k in ("high", "medium", "default")
                     if k in kanal["snippet"]["thumbnails"]), ""),
        "banner": kanal.get("brandingSettings", {}).get("image", {}).get("bannerExternalUrl", ""),
    }}
    for kunci, awal, akhir in (("bulan_ini", awal_ini, None), ("bulan_lalu", awal_lalu, awal_ini)):
        pilih = [(v, t) for v, t in videos if t >= awal and (akhir is None or t < akhir)]
        selesai = akhir is not None and sekarang >= akhir + timedelta(hours=24)
        hasil[kunci] = {"bulan": awal.strftime("%Y-%m"), **hitung(pilih, kanal["id"], selesai)}

    try:
        with open("data.json", encoding="utf-8") as f:
            lama = json.load(f)
        lama.pop("diperbarui", None)
    except (FileNotFoundError, ValueError):
        lama = None
    if lama != hasil:
        hasil["diperbarui"] = sekarang.strftime("%d-%m-%Y %H:%M WIB")
        with open("data.json", "w", encoding="utf-8") as f:
            json.dump(hasil, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
