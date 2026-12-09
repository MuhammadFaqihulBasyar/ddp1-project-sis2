(() => {
  const modeInputs = document.querySelectorAll('input[name="mode"]');
  const bookingField = document.getElementById('booking-time-field');
  const startTime = document.getElementById('start-time');
  const modeHint = document.getElementById('mode-hint');
  const facilitySelect = document.getElementById('facility-select');
  const groupSizeInput = document.getElementById('group-size');
  const durationInput = document.getElementById('duration-mins');

  function updateMode() {
    if (!modeInputs.length) return;
    const mode = document.querySelector('input[name="mode"]:checked')?.value;
    const booking = mode === 'booking';
    bookingField?.classList.toggle('hidden', !booking);
    if (startTime) startTime.required = booking;

    const selected = facilitySelect?.selectedOptions?.[0];
    const maxCap = parseInt(selected?.dataset?.maxCapacity || '0', 10);
    const availCap = parseInt(selected?.dataset?.availableCapacity || '0', 10);
    const maxDur = parseInt(selected?.dataset?.maxDuration || '0', 10);
    const queueCount = parseInt(selected?.dataset?.queueCount || '0', 10);
    const groupSize = parseInt(groupSizeInput?.value || '1', 10);

    if (groupSizeInput && maxCap > 0) groupSizeInput.max = String(maxCap);
    if (durationInput && maxDur > 0) durationInput.max = String(maxDur);

    if (modeHint) {
      if (booking) {
        modeHint.textContent = 'Pilih tanggal dan jam mulai fleksibel. Sistem memeriksa kapasitas kelompok serta hak antrean yang sudah lebih dahulu terdaftar.';
      } else if (selected && selected.value && maxCap > 0) {
        if (groupSize > maxCap) {
          modeHint.textContent = `Jumlah anggota (${groupSize} orang) melebihi kapasitas maksimum fasilitas (${maxCap} orang) dan akan ditolak seluruhnya.`;
        } else if (queueCount > 0 || groupSize > availCap) {
          modeHint.textContent = `Kapasitas saat ini tidak mencukupi untuk langsung mulai (sisa ${availCap} dari ${maxCap} orang, ${queueCount} antrean). Anda dapat mengirim untuk masuk antrean FIFO dengan jadwal tetap berikutnya, atau pilih mode Booking.`;
        } else {
          modeHint.textContent = `Kapasitas tersedia (${availCap} dari ${maxCap} orang). Use Now akan langsung dimulai jika tidak beririsan dengan jadwal berikutnya.`;
        }
      } else {
        modeHint.textContent = 'Jika kapasitas tersedia, penggunaan langsung dimulai. Jika kapasitas tidak cukup, Anda akan masuk antrean FIFO atau dapat memilih Booking.';
      }
    }
    document.querySelectorAll('.mode-option').forEach(el =>
      el.classList.toggle('selected', el.querySelector('input')?.checked)
    );
  }

  modeInputs.forEach(input => input.addEventListener('change', updateMode));
  facilitySelect?.addEventListener('change', updateMode);
  groupSizeInput?.addEventListener('input', updateMode);
  updateMode();

  document.querySelectorAll('.choose-facility').forEach(button =>
    button.addEventListener('click', () => {
      if (facilitySelect) {
        facilitySelect.value = button.dataset.facility;
        updateMode();
        document.querySelector('.registration-heading')?.scrollIntoView({ behavior: 'smooth' });
        facilitySelect.focus({ preventScroll: true });
      }
    })
  );

  const dt = document.getElementById('start-time');
  if (dt) {
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    dt.min = now.toISOString().slice(0, 16);
  }
})();
