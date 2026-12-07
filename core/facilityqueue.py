"""Business logic for FacilityQueue: person-based capacity, urgency-prioritized queue, booking, and recalculated queue schedules."""
from datetime import datetime, timedelta
from database.db_manager import get_connection, init_db


def _dt(value):
    return datetime.fromisoformat(value)


def _iso(value):
    return value.replace(microsecond=0).isoformat()


class FacilityQueue:
    def __init__(self, db_path=None, clock=None):
        self.db_path = db_path
        self.clock = clock or datetime.now
        init_db(db_path)

    def now(self):
        return self.clock().replace(microsecond=0)

    # ---------- Capacity & Sweep-Line Helpers ----------
    def _get_commitments(self, conn, facility_id):
        """Return all active/upcoming capacity commitments as (start_dt, end_dt, group_size)."""
        commitments = []
        for row in conn.execute(
            "SELECT start_time, end_time, group_size FROM sessions WHERE facility_id=? AND status='ACTIVE'",
            (facility_id,),
        ).fetchall():
            commitments.append((_dt(row["start_time"]), _dt(row["end_time"]), int(row["group_size"])))

        for row in conn.execute(
            "SELECT start_time, end_time, group_size FROM bookings WHERE facility_id=? AND status='SCHEDULED'",
            (facility_id,),
        ).fetchall():
            commitments.append((_dt(row["start_time"]), _dt(row["end_time"]), int(row["group_size"])))

        for row in conn.execute(
            """SELECT scheduled_start, scheduled_end, group_size FROM queue_entries
               WHERE facility_id=? AND status='WAITING' AND scheduled_start IS NOT NULL AND scheduled_end IS NOT NULL""",
            (facility_id,),
        ).fetchall():
            commitments.append((_dt(row["scheduled_start"]), _dt(row["scheduled_end"]), int(row["group_size"])))

        return commitments

    @staticmethod
    def _max_load_in_window(commitments, window_start, window_end):
        """Return peak number of people occupying the facility at any moment in [window_start, window_end)."""
        events = []
        for c_start, c_end, size in commitments:
            if c_start < window_end and c_end > window_start:
                seg_start = max(c_start, window_start)
                seg_end = min(c_end, window_end)
                if seg_start < seg_end:
                    events.append((seg_start, size))
                    events.append((seg_end, -size))
        events.sort(key=lambda item: (item[0], item[1]))
        current_load = 0
        peak_load = 0
        for _, delta in events:
            current_load += delta
            if current_load > peak_load:
                peak_load = current_load
        return peak_load

    def _is_capacity_available(self, commitments, window_start, window_end, group_size, max_capacity):
        if group_size <= 0 or group_size > max_capacity:
            return False
        return (self._max_load_in_window(commitments, window_start, window_end) + group_size) <= max_capacity

    def _find_earliest_slot(self, commitments, earliest_start, duration_mins, group_size, max_capacity):
        """Find earliest [start, start + duration) >= earliest_start where capacity fits."""
        duration = timedelta(minutes=duration_mins)
        candidates = {earliest_start}
        for _, c_end, _ in commitments:
            if c_end > earliest_start:
                candidates.add(c_end)
        for cand_start in sorted(candidates):
            cand_end = cand_start + duration
            if self._is_capacity_available(commitments, cand_start, cand_end, group_size, max_capacity):
                return cand_start, cand_end
        raise ValueError("Tidak ditemukan jadwal yang sesuai dengan kapasitas fasilitas.")

    # ---------- Manual Facility Configuration (from code) ----------
    def configure_facilities(self, facility_configs):
        """Sync facilities defined directly in code without altering existing schedules."""
        with get_connection(self.db_path) as conn:
            for name, category, max_duration_mins, max_capacity in facility_configs:
                name, category = name.strip(), category.strip()
                max_duration_mins = int(max_duration_mins)
                max_capacity = int(max_capacity)
                if not name or not category or max_duration_mins <= 0 or max_capacity <= 0:
                    raise ValueError(f"Konfigurasi fasilitas tidak valid: {name}")
                existing = conn.execute(
                    "SELECT facility_id FROM facilities WHERE name=?", (name,)
                ).fetchone()
                if existing:
                    conn.execute(
                        """UPDATE facilities
                           SET category=?, max_duration_mins=?, max_capacity=?, is_active=1
                           WHERE facility_id=?""",
                        (category, max_duration_mins, max_capacity, existing["facility_id"]),
                    )
                else:
                    conn.execute(
                        "INSERT INTO facilities(name, category, max_duration_mins, max_capacity) VALUES (?, ?, ?, ?)",
                        (name, category, max_duration_mins, max_capacity),
                    )

    def list_facilities(self):
        self.sync_all()
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM facilities WHERE is_active=1 ORDER BY facility_id"
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                active_rows = conn.execute(
                    "SELECT * FROM sessions WHERE facility_id=? AND status='ACTIVE' ORDER BY start_time, session_id",
                    (row["facility_id"],),
                ).fetchall()
                active_sessions = [dict(r) for r in active_rows]
                current_people = sum(int(s["group_size"]) for s in active_sessions)
                item["active_sessions"] = active_sessions
                item["current_people"] = current_people
                item["available_capacity"] = max(0, int(item["max_capacity"]) - current_people)
                result.append(item)
            return result

    # ---------- Booking ----------
    def create_booking(self, facility_id, user_name, room_number, start_time, duration_mins, group_size=1):
        user_name, room_number = user_name.strip(), room_number.strip()
        start = _dt(start_time) if isinstance(start_time, str) else start_time
        start = start.replace(microsecond=0)
        duration_mins = int(duration_mins)
        group_size = int(group_size)
        end = start + timedelta(minutes=duration_mins)
        now = self.now()

        if not user_name or not room_number:
            raise ValueError("Nama dan nomor kamar wajib diisi.")
        if group_size <= 0:
            raise ValueError("Jumlah anggota kelompok minimal 1 orang.")
        if start <= now:
            raise ValueError("Booking harus dijadwalkan pada waktu mendatang.")

        self.sync_facility(facility_id)
        with get_connection(self.db_path) as conn:
            facility = conn.execute(
                "SELECT * FROM facilities WHERE facility_id=? AND is_active=1", (facility_id,)
            ).fetchone()
            if not facility:
                raise ValueError("Fasilitas tidak ditemukan atau tidak aktif.")
            max_cap = int(facility["max_capacity"])
            max_dur = int(facility["max_duration_mins"])
            if group_size > max_cap:
                raise ValueError(
                    f"Pendaftaran ditolak: jumlah anggota ({group_size} orang) melebihi kapasitas maksimum fasilitas ({max_cap} orang)."
                )
            if duration_mins <= 0 or duration_mins > max_dur:
                raise ValueError(f"Durasi booking harus antara 1 hingga {max_dur} menit.")

            commitments = self._get_commitments(conn, facility_id)
            if not self._is_capacity_available(commitments, start, end, group_size, max_cap):
                peak = self._max_load_in_window(commitments, start, end)
                remaining = max(0, max_cap - peak)
                raise ValueError(
                    f"Kapasitas fasilitas tidak mencukupi pada jadwal tersebut (tersisa {remaining} dari {max_cap} orang, dibutuhkan {group_size} orang)."
                )

            cur = conn.execute(
                """INSERT INTO bookings(facility_id, user_name, room_number, group_size, start_time, end_time, status, created_at)
                   VALUES(?, ?, ?, ?, ?, ?, 'SCHEDULED', ?)""",
                (facility_id, user_name, room_number, group_size, _iso(start), _iso(end), _iso(now)),
            )
            booking_id = cur.lastrowid
        self.sync_facility(facility_id)
        return booking_id

    def list_bookings(self, facility_id):
        self.sync_facility(facility_id)
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM bookings WHERE facility_id=?
                   ORDER BY start_time, created_at, booking_id""",
                (facility_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---------- Use Now / Priority Queue ----------
    def use_now(self, facility_id, user_name, room_number, duration_mins, group_size=1, urgency="NORMAL"):
        user_name, room_number = user_name.strip(), room_number.strip()
        duration_mins = int(duration_mins)
        group_size = int(group_size)
        urgency = str(urgency).upper()
        if urgency not in ("NORMAL", "HIGH"):
            raise ValueError("Prioritas antrean tidak valid.")
        if not user_name or not room_number:
            raise ValueError("Nama dan nomor kamar wajib diisi.")
        if group_size <= 0:
            raise ValueError("Jumlah anggota kelompok minimal 1 orang.")

        self.sync_facility(facility_id)
        now = self.now()
        with get_connection(self.db_path) as conn:
            facility = conn.execute(
                "SELECT * FROM facilities WHERE facility_id=? AND is_active=1", (facility_id,)
            ).fetchone()
            if not facility:
                raise ValueError("Fasilitas tidak ditemukan atau tidak aktif.")
            max_cap = int(facility["max_capacity"])
            max_dur = int(facility["max_duration_mins"])
            if group_size > max_cap:
                raise ValueError(
                    f"Pendaftaran ditolak: jumlah anggota ({group_size} orang) melebihi kapasitas maksimum fasilitas ({max_cap} orang)."
                )
            if duration_mins <= 0 or duration_mins > max_dur:
                raise ValueError(f"Durasi penggunaan harus antara 1 hingga {max_dur} menit.")

            waiting = conn.execute(
                """SELECT * FROM queue_entries WHERE facility_id=? AND status='WAITING'
                   ORDER BY CASE urgency WHEN 'HIGH' THEN 0 ELSE 1 END, created_at, queue_id""",
                (facility_id,),
            ).fetchall()
            commitments = self._get_commitments(conn, facility_id)
            end = now + timedelta(minutes=duration_mins)

            if not waiting and self._is_capacity_available(commitments, now, end, group_size, max_cap):
                cur = conn.execute(
                    """INSERT INTO sessions(facility_id, user_name, room_number, group_size, start_time, end_time, source, status)
                       VALUES(?, ?, ?, ?, ?, ?, 'WALK_IN', 'ACTIVE')""",
                    (facility_id, user_name, room_number, group_size, _iso(now), _iso(end)),
                )
                return {
                    "status": "STARTED",
                    "session_id": cur.lastrowid,
                    "queue_position": None,
                    "start_time": _iso(now),
                    "end_time": _iso(end),
                    "group_size": group_size,
                }

            cur = conn.execute(
                """INSERT INTO queue_entries(
                       facility_id, user_name, room_number, group_size, urgency, duration_mins,
                       scheduled_start, scheduled_end, created_at, status
                   ) VALUES(?, ?, ?, ?, ?, ?, NULL, NULL, ?, 'WAITING')""",
                (facility_id, user_name, room_number, group_size, urgency, duration_mins, _iso(now)),
            )
            queue_id = cur.lastrowid
            self._recalculate_waiting_queue(conn, facility_id, now)
            ordered_ids = [row["queue_id"] for row in conn.execute(
                """SELECT queue_id FROM queue_entries WHERE facility_id=? AND status='WAITING'
                   ORDER BY CASE urgency WHEN 'HIGH' THEN 0 ELSE 1 END, created_at, queue_id""",
                (facility_id,),
            ).fetchall()]
            position = ordered_ids.index(queue_id) + 1
            queued = conn.execute("SELECT scheduled_start, scheduled_end FROM queue_entries WHERE queue_id=?", (queue_id,)).fetchone()
            return {
                "status": "QUEUED",
                "queue_id": queue_id,
                "queue_position": position,
                "scheduled_start": queued["scheduled_start"],
                "scheduled_end": queued["scheduled_end"],
                "group_size": group_size,
                "urgency": urgency,
            }

    def list_queue(self, facility_id):
        self.sync_facility(facility_id)
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM queue_entries WHERE facility_id=? AND status='WAITING'
                   ORDER BY CASE urgency WHEN 'HIGH' THEN 0 ELSE 1 END, created_at, queue_id""",
                (facility_id,),
            ).fetchall()
            return [dict(r, position=i + 1) for i, r in enumerate(rows)]

    def cancel_queue_entry(self, queue_id):
        """Cancel a queue entry without shifting or advancing any other assigned schedules."""
        with get_connection(self.db_path) as conn:
            cur = conn.execute(
                "UPDATE queue_entries SET status='CANCELLED' WHERE queue_id=? AND status='WAITING'",
                (queue_id,),
            )
        return cur.rowcount > 0

    # ---------- Priority queue scheduler ----------
    def _recalculate_waiting_queue(self, conn, facility_id, now):
        """Rebuild waiting times by urgency first, then original registration time."""
        facility = conn.execute(
            "SELECT max_capacity FROM facilities WHERE facility_id=?", (facility_id,)
        ).fetchone()
        if not facility:
            return
        max_cap = int(facility["max_capacity"])
        waiting = conn.execute(
            """SELECT * FROM queue_entries WHERE facility_id=? AND status='WAITING'
               ORDER BY CASE urgency WHEN 'HIGH' THEN 0 ELSE 1 END, created_at, queue_id""",
            (facility_id,),
        ).fetchall()
        conn.execute(
            "UPDATE queue_entries SET scheduled_start=NULL, scheduled_end=NULL WHERE facility_id=? AND status='WAITING'",
            (facility_id,),
        )
        for entry in waiting:
            commitments = self._get_commitments(conn, facility_id)
            s_start, s_end = self._find_earliest_slot(
                commitments, now, int(entry["duration_mins"]), int(entry["group_size"]), max_cap
            )
            conn.execute(
                "UPDATE queue_entries SET scheduled_start=?, scheduled_end=? WHERE queue_id=?",
                (_iso(s_start), _iso(s_end), entry["queue_id"]),
            )

    def sync_facility(self, facility_id):
        now = self.now()
        now_iso = _iso(now)
        with get_connection(self.db_path) as conn:
            conn.execute(
                "UPDATE sessions SET status='COMPLETED' WHERE facility_id=? AND status='ACTIVE' AND end_time<=?",
                (facility_id, now_iso),
            )
            conn.execute(
                "UPDATE bookings SET status='COMPLETED' WHERE facility_id=? AND status IN ('SCHEDULED','IN_PROGRESS') AND end_time<=?",
                (facility_id, now_iso),
            )
            due_bookings = conn.execute(
                """SELECT * FROM bookings WHERE facility_id=? AND status='SCHEDULED'
                   AND start_time<=? AND end_time>? ORDER BY start_time, created_at, booking_id""",
                (facility_id, now_iso, now_iso),
            ).fetchall()
            for booking in due_bookings:
                conn.execute(
                    "UPDATE bookings SET status='IN_PROGRESS' WHERE booking_id=?",
                    (booking["booking_id"],),
                )
                conn.execute(
                    """INSERT INTO sessions(facility_id, user_name, room_number, group_size, start_time, end_time, source, booking_id, status)
                       VALUES(?, ?, ?, ?, ?, ?, 'BOOKING', ?, 'ACTIVE')""",
                    (
                        facility_id,
                        booking["user_name"],
                        booking["room_number"],
                        booking["group_size"],
                        booking["start_time"],
                        booking["end_time"],
                        booking["booking_id"],
                    ),
                )

            self._recalculate_waiting_queue(conn, facility_id, now)
            waiting = conn.execute(
                """SELECT * FROM queue_entries WHERE facility_id=? AND status='WAITING'
                   ORDER BY CASE urgency WHEN 'HIGH' THEN 0 ELSE 1 END, created_at, queue_id""",
                (facility_id,),
            ).fetchall()
            for entry in waiting:
                s_start = _dt(entry["scheduled_start"])
                s_end = _dt(entry["scheduled_end"])
                if s_start > now:
                    continue
                conn.execute(
                    "UPDATE queue_entries SET status='SERVED' WHERE queue_id=?",
                    (entry["queue_id"],),
                )
                session_status = "COMPLETED" if s_end <= now else "ACTIVE"
                conn.execute(
                    """INSERT INTO sessions(facility_id, user_name, room_number, group_size, start_time, end_time, source, status)
                       VALUES(?, ?, ?, ?, ?, ?, 'QUEUE', ?)""",
                    (
                        facility_id,
                        entry["user_name"],
                        entry["room_number"],
                        entry["group_size"],
                        entry["scheduled_start"],
                        entry["scheduled_end"],
                        session_status,
                    ),
                )

    def sync_all(self):
        with get_connection(self.db_path) as conn:
            ids = [
                r["facility_id"]
                for r in conn.execute("SELECT facility_id FROM facilities WHERE is_active=1").fetchall()
            ]
        for facility_id in ids:
            self.sync_facility(facility_id)
