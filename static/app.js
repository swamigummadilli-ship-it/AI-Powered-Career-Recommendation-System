document.addEventListener('DOMContentLoaded', () => {
    // 1. Slider values updates in real-time
    const sliders = document.querySelectorAll('.slider-container input[type=range]');
    sliders.forEach(slider => {
        const valSpan = slider.parentElement.querySelector('.slider-val');
        if (valSpan) {
            valSpan.textContent = slider.value;
            slider.addEventListener('input', () => {
                valSpan.textContent = slider.value;
            });
        }
    });

    // 2. Drag and Drop Zone handler
    const uploadZone = document.getElementById('uploadZone');
    const fileInput = document.getElementById('resumeInput');
    if (uploadZone && fileInput) {
        uploadZone.addEventListener('click', () => fileInput.click());

        uploadZone.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadZone.classList.add('dragover');
        });

        ['dragleave', 'drop'].forEach(eventName => {
            uploadZone.addEventListener(eventName, () => {
                uploadZone.classList.remove('dragover');
            });
        });

        uploadZone.addEventListener('drop', (e) => {
            e.preventDefault();
            if (e.dataTransfer.files.length) {
                fileInput.files = e.dataTransfer.files;
                updateUploadZoneText(fileInput.files[0].name);
            }
        });

        fileInput.addEventListener('change', () => {
            if (fileInput.files.length) {
                updateUploadZoneText(fileInput.files[0].name);
            }
        });

        function updateUploadZoneText(name) {
            const textEl = uploadZone.querySelector('p');
            const iconEl = uploadZone.querySelector('.upload-icon');
            if (textEl) {
                textEl.innerHTML = `<strong>Selected file:</strong> ${name}<br><span style="font-size: 0.8rem; color: #14b8a6;">Click or drag to replace</span>`;
            }
            if (iconEl) {
                iconEl.innerHTML = '📄';
                iconEl.style.color = '#14b8a6';
            }
        }
    }

    // 3. 6-Digit OTP Box Grid Auto-tabbing & Backspace Handler
    const otpBoxes = document.querySelectorAll('.otp-box');
    const otpForm = document.getElementById('otpForm');
    if (otpBoxes.length > 0 && otpForm) {
        // Auto focus first box
        otpBoxes[0].focus();

        otpBoxes.forEach((box, index) => {
            // Auto tab forward
            box.addEventListener('input', (e) => {
                // Keep only last char if user copy-pastes
                if (box.value.length > 1) {
                    box.value = box.value.slice(-1);
                }
                
                if (box.value.length === 1 && index < otpBoxes.length - 1) {
                    otpBoxes[index + 1].focus();
                }
            });

            // Handle Backspace (go backward)
            box.addEventListener('keydown', (e) => {
                if (e.key === 'Backspace') {
                    if (box.value.length === 0 && index > 0) {
                        otpBoxes[index - 1].focus();
                        otpBoxes[index - 1].value = ''; // Clear previous digit
                    } else {
                        box.value = '';
                    }
                }
            });
        });

        // Intercept form submit and concatenate the digits
        otpForm.addEventListener('submit', (e) => {
            let combinedCode = '';
            otpBoxes.forEach(box => {
                combinedCode += box.value.trim();
            });

            // Create a hidden input containing the consolidated passcode
            const hiddenCode = document.createElement('input');
            hiddenCode.type = 'hidden';
            hiddenCode.name = 'otp_code';
            hiddenCode.value = combinedCode;
            otpForm.appendChild(hiddenCode);
        });
    }

    // 4. Auto-dismiss flash toast notifications
    const flashMessages = document.querySelectorAll('.flash-message');
    flashMessages.forEach(msg => {
        const timer = setTimeout(() => {
            dismissMessage(msg);
        }, 6000);

        const closeBtn = msg.querySelector('.flash-close');
        if (closeBtn) {
            closeBtn.addEventListener('click', () => {
                clearTimeout(timer);
                dismissMessage(msg);
            });
        }
    });

    function dismissMessage(el) {
        el.style.transition = 'opacity 0.4s ease, transform 0.4s ease';
        el.style.opacity = '0';
        el.style.transform = 'translateY(-20px)';
        setTimeout(() => el.remove(), 400);
    }

    // 5. Setup Dash and Results Charts
    initializeCharts();
});

function initializeCharts() {
    if (typeof Chart === 'undefined') return;

    // 1. Placement Readiness gauge
    const gaugeCtx = document.getElementById('readinessGauge');
    if (gaugeCtx) {
        const score = parseFloat(gaugeCtx.dataset.score || 0);
        const remaining = 100 - score;
        
        let color = '#ef4444'; // Red
        if (score >= 65) {
            color = '#10b981'; // Green
        } else if (score >= 40) {
            color = '#f59e0b'; // Amber
        }

        new Chart(gaugeCtx, {
            type: 'doughnut',
            data: {
                datasets: [{
                    data: [score, remaining],
                    backgroundColor: [color, 'rgba(255, 255, 255, 0.04)'],
                    borderWidth: 0,
                    circumference: 180,
                    rotation: 270,
                    cutout: '82%',
                    borderRadius: score >= 95 ? [8, 8] : [8, 0]
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: { enabled: false }
                }
            }
        });
    }

    // 2. Metrics Radar profile chart
    const radarCtx = document.getElementById('scoresChart');
    if (radarCtx) {
        const coding = parseFloat(radarCtx.dataset.coding || 0);
        const aptitude = parseFloat(radarCtx.dataset.aptitude || 0);
        const communication = parseFloat(radarCtx.dataset.communication || 0);
        const projects = parseFloat(radarCtx.dataset.projects || 0) * 16.6;
        const skillMatch = parseFloat(radarCtx.dataset.skillmatch || 0);

        new Chart(radarCtx, {
            type: 'radar',
            data: {
                labels: ['Coding', 'Aptitude', 'Communication', 'Projects', 'Skill Match'],
                datasets: [{
                    label: 'Scores',
                    data: [coding, aptitude, communication, Math.min(100, projects), skillMatch],
                    backgroundColor: 'rgba(99, 102, 241, 0.25)',
                    borderColor: 'rgba(99, 102, 241, 0.85)',
                    borderWidth: 2,
                    pointBackgroundColor: '#14b8a6',
                    pointBorderColor: '#ffffff',
                    pointHoverBackgroundColor: '#ffffff',
                    pointRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    r: {
                        angleLines: { color: 'rgba(255, 255, 255, 0.08)' },
                        grid: { color: 'rgba(255, 255, 255, 0.08)' },
                        pointLabels: {
                            color: '#e5e7eb',
                            font: { family: 'Inter', size: 10, weight: '500' }
                        },
                        ticks: {
                            color: '#6b7280',
                            backdropColor: 'transparent',
                            beginAtZero: true,
                            max: 100,
                            stepSize: 20
                        }
                    }
                },
                plugins: {
                    legend: { display: false }
                }
            }
        });
    }

    // 3. Historical Trends Line chart
    const historyCtx = document.getElementById('historyChart');
    if (historyCtx) {
        const historyData = JSON.parse(historyCtx.dataset.history || '[]');
        const labels = historyData.map(h => h.date);
        const scores = historyData.map(h => h.score);

        new Chart(historyCtx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Readiness Index',
                    data: scores,
                    borderColor: '#14b8a6',
                    backgroundColor: 'rgba(20, 184, 166, 0.08)',
                    fill: true,
                    tension: 0.35,
                    borderWidth: 2,
                    pointBackgroundColor: '#14b8a6',
                    pointBorderColor: '#ffffff',
                    pointRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        min: 0,
                        max: 100,
                        grid: { color: 'rgba(255, 255, 255, 0.04)' },
                        ticks: { color: '#9ca3af' }
                    },
                    x: {
                        grid: { display: false },
                        ticks: { color: '#9ca3af' }
                    }
                },
                plugins: {
                    legend: { display: false }
                }
            }
        });
    }
}
