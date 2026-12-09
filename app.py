from flask import Flask, flash, redirect, render_template, request, url_for
from core.facilityqueue import FacilityQueue

# ==============================================================================
# KONFIGURASI FASILITAS MANUAL (Edit langsung di VS Code lalu jalankan ulang)
# Format: (Nama Fasilitas, Kategori, Durasi Maksimum [menit], Kapasitas Maksimum [orang])
# ==============================================================================
DAFTAR_FASILITAS = [
    ("Ruang Diskusi Utama", "Ruang Belajar", 120, 6),
    ("Ruang Meeting Lantai 2", "Meeting", 90, 8),
    ("Mesin Cuci 1", "Laundry", 60, 1),
]

app = Flask(__name__)
app.secret_key = "facilityqueue-local-key"
system = FacilityQueue()
system.configure_facilities(DAFTAR_FASILITAS)


def facility_cards():
    cards = []
    for facility in system.list_facilities():
        fid = facility["facility_id"]
        cards.append({
            **facility,
            "queue": system.list_queue(fid),
            "bookings": [
                b for b in system.list_bookings(fid) if b["status"] in ("SCHEDULED", "IN_PROGRESS")
            ][:4],
        })
    return cards


@app.get("/")
def home():
    return render_template("user.html", facilities=facility_cards())


@app.post("/register")
def register():
    mode = request.form.get("mode")
    try:
        facility_id = int(request.form.get("facility_id", ""))
        name = request.form.get("user_name", "").strip()
        room = request.form.get("room_number", "").strip()
        duration = int(request.form.get("duration_mins", ""))
        group_size = int(request.form.get("group_size", "1") or "1")
        if mode == "use_now":
            result = system.use_now(facility_id, name, room, duration, group_size=group_size)
            if result["status"] == "STARTED":
                flash(
                    f"Penggunaan dimulai untuk {group_size} orang ({result['start_time'][11:16]}–{result['end_time'][11:16]}). Selamat menggunakan fasilitas!",
                    "success",
                )
            else:
                flash(
                    f"Kapasitas saat ini belum cukup. Kelompok Anda ({group_size} orang) masuk antrean FIFO nomor {result['queue_position']} "
                    f"dengan jadwal tetap {result['scheduled_start'].replace('T', ' ')}–{result['scheduled_end'][11:16]}.",
                    "success",
                )
        elif mode == "booking":
            start_time = request.form.get("start_time", "").strip()
            system.create_booking(facility_id, name, room, start_time, duration, group_size=group_size)
            flash(f"Booking berhasil dibuat untuk {group_size} orang.", "success")
        else:
            raise ValueError("Pilih jenis pendaftaran terlebih dahulu.")
    except (ValueError, TypeError) as exc:
        flash(str(exc) or "Data pendaftaran belum lengkap.", "error")
    return redirect(url_for("home"))


@app.post("/queue/<int:queue_id>/cancel")
def user_cancel_queue(queue_id):
    if system.cancel_queue_entry(queue_id):
        flash("Antrean berhasil dibatalkan. Jadwal antrean dan booking lainnya tetap.", "success")
    else:
        flash("Antrean tidak ditemukan atau sudah dimulai.", "error")
    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(debug=True)
