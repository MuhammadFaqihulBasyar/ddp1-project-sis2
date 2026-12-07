# FacilityQueue — Versi Ringkas (Frontend Web Tanpa Menu Admin)

Versi ini mempertahankan seluruh tampilan web user (`templates/user.html`) dan logika inti (kapasitas berbasis jumlah orang, antrean FIFO, booking fleksibel, serta jadwal mutlak), tetapi menghilangkan menu login/dashboard admin.

## Cara Menambah atau Mengubah Fasilitas di VS Code

1. Buka file `app.py`.
2. Edit bagian `DAFTAR_FASILITAS` di bagian atas file:
   ```python
   DAFTAR_FASILITAS = [
       ("Ruang Diskusi Utama", "Ruang Belajar", 120, 6),
       ("Ruang Meeting Lantai 2", "Meeting", 90, 8),
       ("Mesin Cuci 1", "Laundry", 60, 1),
   ]
   ```
   Format setiap baris: `(Nama Fasilitas, Kategori, Durasi Maksimum dalam menit, Kapasitas Maksimum dalam orang)`.
3. Simpan file (`Ctrl + S`) dan jalankan ulang `python app.py`. Data transaksi lama di `facilityqueue.db` tetap aman dan tidak terhapus.

## Cara Menjalankan

```powershell
pip install -r requirements.txt
python app.py
```
Lalu buka `http://127.0.0.1:5000` di browser.
