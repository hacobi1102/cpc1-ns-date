/**
 * static/app.js - Logic điều khiển Dashboard CPC1 (FastAPI + HTML/JS).
 * Quản lý nạp dữ liệu, biểu đồ Plotly, DataTables, và cấu hình hệ thống.
 */

const app = (function () {
    // 1. Cấu hình bảng màu & nhãn cảnh báo CPC1
    const ALERT_COLORS = {
        'expired': { bg: '#6e6e6e', text: '#ffffff', label: '⚫ Hết hạn' },
        'red':     { bg: '#ff4444', text: '#ffffff', label: '🔴 Nguy hiểm' },
        'orange':  { bg: '#ff8c00', text: '#ffffff', label: '🟠 Cảnh báo' },
        'yellow':  { bg: '#ffd700', text: '#000000', label: '🟡 Lưu ý' },
        'green':   { bg: '#00c851', text: '#ffffff', label: '🟢 An toàn' }
    };

    const ALERT_ORDER = ['expired', 'red', 'orange', 'yellow', 'green'];

    // Ngôn ngữ tiếng Việt cho DataTables
    const dtLanguage = {
        sProcessing: "Đang tải dữ liệu...",
        sLengthMenu: "Hiển thị _MENU_ dòng",
        sZeroRecords: "Không tìm thấy dữ liệu phù hợp",
        sInfo: "Hiển thị _START_ đến _END_ trong tổng số _TOTAL_ dòng",
        sInfoEmpty: "Hiển thị 0 đến 0 trong 0 dòng",
        sInfoFiltered: "(lọc từ _MAX_ dòng)",
        sSearch: "",
        sSearchPlaceholder: "🔎 Tìm tên thuốc, mã SP, số lô, kho...",
        oPaginate: {
            sFirst: "Đầu",
            sPrevious: "Trước",
            sNext: "Sau",
            sLast: "Cuối"
        }
    };

    let dtShort = null;
    let dtDetails = null;
    let overviewLoaded = false;
    let lastFilterKey = '';
    let currentRole = null;
    const appFetch = async (url, options) => {
        const response = await fetch(url, options);
        if (response.status === 401 && !url.startsWith('/api/auth/')) location.replace('/login');
        return response;
    };

    // Helper: Định dạng số kiểu Việt Nam (dấu chấm phân cách hàng nghìn)
    function fmtVN(val) {
        if (val === null || val === undefined || isNaN(val)) return '0';
        return Math.round(Number(val)).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    }

    // Helper: Escape HTML entities chống lỗ hổng DOM XSS
    function escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    // Helper: Header xác thực
    function authHeaders() {
        return {}; // Same-origin HttpOnly session cookie; never store bearer tokens in JS.
    }

    // Helper: Hiển thị Toast thông báo hiện đại (Success, Warning, Error, Info)
    function showToast(message, type = 'info', duration = 3500) {
        const container = document.getElementById('toast-container');
        if (!container) return;

        const icons = {
            success: '✅',
            error: '❌',
            warning: '⚠️',
            info: 'ℹ️'
        };
        const borders = {
            success: 'border-l-4 border-emerald-500 bg-white text-emerald-950 shadow-md',
            error: 'border-l-4 border-rose-500 bg-white text-rose-950 shadow-md',
            warning: 'border-l-4 border-amber-500 bg-white text-amber-950 shadow-md',
            info: 'border-l-4 border-[#3db6b8] bg-white text-slate-800 shadow-md'
        };

        const toast = document.createElement('div');
        toast.className = `pointer-events-auto flex items-start gap-3 p-3.5 rounded-xl border text-sm font-medium transition-all duration-300 transform translate-x-12 opacity-0 ${borders[type] || borders.info}`;
        
        toast.innerHTML = `
            <span class="text-base flex-shrink-0 mt-0.5">${icons[type] || icons.info}</span>
            <div class="flex-1 leading-snug break-words text-slate-800">${escapeHtml(message)}</div>
            <button type="button" class="text-slate-400 hover:text-slate-700 text-xs font-bold px-1.5 py-0.5 rounded transition">✕</button>
        `;

        const closeBtn = toast.querySelector('button');
        const dismiss = () => {
            toast.classList.add('opacity-0', 'translate-x-12');
            setTimeout(() => {
                if (toast.parentElement) toast.parentElement.removeChild(toast);
            }, 300);
        };

        closeBtn.addEventListener('click', dismiss);
        container.appendChild(toast);

        requestAnimationFrame(() => {
            toast.classList.remove('opacity-0', 'translate-x-12');
        });

        if (duration > 0) {
            setTimeout(dismiss, duration);
        }
    }

    // 2. Chuyển đổi Tab
    function switchTab(tabName) {
        document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
        const targetBtn = document.querySelector(`.tab-btn[onclick*="'${tabName}'"]`);
        if (targetBtn) targetBtn.classList.add('active');

        document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
        const targetContent = document.getElementById(`tab-${tabName}`);
        if (targetContent) targetContent.classList.add('active');

        if (tabName === 'overview') {
            loadOverview(true);
        } else if (tabName === 'short-expiry') {
            loadShortExpiry(true);
        } else if (tabName === 'details') {
            loadFilters().then(() => loadDetails(true));
        } else if (tabName === 'settings') {
            if (currentRole === 'admin') {
                loadSettings();
            }
        }
    }

    // 3. Tab 1: Tổng quan
    async function loadOverview(force = false) {
        if (overviewLoaded && !force) return;
        try {
            const res = await appFetch('/api/overview');
            if (!res.ok) return;
            const data = await res.json();
            if (!data.has_data) {
                document.getElementById('file-info-badge').textContent = data.file_info?.warning || 'Không có dữ liệu hợp lệ';
                return;
            }
            overviewLoaded = true;

            // Thông tin file
            const fInfo = data.file_info || {};
            document.getElementById('file-info-badge').innerHTML = 
                '🕐 Cập nhật: <b>' + escapeHtml(fInfo.file_time || 'N/A') + '</b>' + (fInfo.warning ? '<br>⚠️ ' + escapeHtml(fInfo.warning) : '');

            // 5 Thẻ KPI Cards
            const th = data.thresholds || { red_months: 3, orange_months: 6, yellow_months: 12 };
            const counts = data.summary?.alert_counts || {};
            const kpiItems = [
                { level: 'expired', label: '⚫ Hết hạn', value: counts.expired || 0 },
                { level: 'red', label: `🔴 ≤ ${th.red_months} tháng`, value: counts.red || 0 },
                { level: 'orange', label: `🟠 ≤ ${th.orange_months} tháng`, value: counts.orange || 0 },
                { level: 'yellow', label: `🟡 ≤ ${th.yellow_months} tháng`, value: counts.yellow || 0 },
                { level: 'green', label: '🟢 An toàn', value: counts.green || 0 }
            ];

            const kpiContainer = document.getElementById('kpi-container');
            kpiContainer.innerHTML = kpiItems.map(item => {
                const conf = ALERT_COLORS[item.level];
                const extraClass = (item.level === 'expired') ? 'kpi-card-expired hidden sm:block' : '';
                return `
                    <div class="kpi-card ${extraClass}" style="background-color: ${conf.bg}; color: ${conf.text};">
                        <div class="kpi-number">${fmtVN(item.value)}</div>
                        <div class="kpi-label">${item.label}</div>
                    </div>
                `;
            }).join('');

            // Vẽ biểu đồ tròn và bảng xếp hạng Top 10
            if (data.charts) {
                renderPieChart(data.charts.pie);
                renderTop10Table(data.charts.top10);
            }
        } catch (e) {
            console.error("Lỗi khi tải tổng quan:", e);
        }
    }

    function renderPieChart(pieData) {
        if (!pieData || !Array.isArray(pieData)) return;
        const labels = pieData.map(d => d.label);
        const values = pieData.map(d => d.value);
        const colors = pieData.map(d => d.color);

        const trace = [{
            type: 'pie',
            hole: 0.4,
            labels: labels,
            values: values,
            marker: { colors: colors },
            texttemplate: "%{percent}",
            textfont: { family: "'Inter', sans-serif", size: 11 },
            hoverinfo: 'label+value+percent'
        }];

        const layout = {
            font: { family: "'Inter', -apple-system, BlinkMacSystemFont, sans-serif", color: '#1e293b' },
            margin: { l: 20, r: 20, t: 20, b: 60 },
            showlegend: true,
            legend: { orientation: "h", yanchor: "bottom", y: -0.22, xanchor: "center", x: 0.5, font: { family: "'Inter', sans-serif", size: 10.5 } }
        };
        Plotly.react('chart-pie', trace, layout, { responsive: true, displayModeBar: false });
    }

    function renderTop10Table(top10Data) {
        const tbody = document.getElementById('top10-body');
        if (!tbody) return;
        if (!top10Data || !Array.isArray(top10Data) || top10Data.length === 0) {
            tbody.innerHTML = '<tr><td colspan="5" class="p-4 text-center text-slate-400">Không có dữ liệu thuốc sắp hết hạn.</td></tr>';
            return;
        }

        const ALERT_TEXT_COLORS = {
            'expired': '#6e6e6e',
            'red': '#dc2626',
            'orange': '#ea580c',
            'yellow': '#b45309',
            'green': '#16a34a'
        };

        tbody.innerHTML = top10Data.map((d, idx) => {
            const rank = idx + 1;
            let rankBadge = '';
            if (rank === 1) {
                rankBadge = '<span class="inline-flex items-center justify-center w-5 h-5 rounded-full bg-amber-400 text-slate-900 font-bold text-[11px] shadow-sm">1</span>';
            } else if (rank === 2) {
                rankBadge = '<span class="inline-flex items-center justify-center w-5 h-5 rounded-full bg-slate-300 text-slate-800 font-bold text-[11px] shadow-sm">2</span>';
            } else if (rank === 3) {
                rankBadge = '<span class="inline-flex items-center justify-center w-5 h-5 rounded-full bg-amber-600 text-white font-bold text-[11px] shadow-sm">3</span>';
            } else {
                rankBadge = `<span class="inline-flex items-center justify-center w-5 h-5 rounded-full bg-slate-100 text-slate-600 font-semibold text-[11px]">${rank}</span>`;
            }

            const textColor = ALERT_TEXT_COLORS[d.alert_level] || '#1e293b';
            const monthsFormatted = (d.months !== null && d.months !== undefined) ? 
                Number(d.months).toFixed(1).replace('.', ',') : '';

            const safeName = escapeHtml(d.name || '');
            const safeExpDate = escapeHtml(d.exp_date || '');

            return `
                <tr class="hover:bg-slate-50 transition border-b border-slate-200">
                    <td class="text-center align-middle">${rankBadge}</td>
                    <td class="text-left align-middle font-semibold break-words" style="color: ${textColor};">
                        ${safeName}
                    </td>
                    <td class="text-center align-middle whitespace-nowrap text-slate-600">${safeExpDate}</td>
                    <td class="text-right align-middle whitespace-nowrap font-bold text-amber-700">${monthsFormatted}</td>
                    <td class="text-right align-middle whitespace-nowrap font-bold text-slate-800">${fmtVN(d.on_hand)}</td>
                </tr>
            `;
        }).join('');
    }

    // 4. Định nghĩa các cột dùng chung cho DataTables
    const commonTableColumns = [
        {
            data: 'alert_label',
            className: 'text-center align-middle whitespace-nowrap',
            render: function (data, type, row) {
                const level = (row.alert_level || '').replace(/[^a-z]/g, '');
                return `<span class="alert-badge alert-${level}">${escapeHtml(data || '')}</span>`;
            }
        },
        { 
            data: 'Item Name', 
            defaultContent: '', 
            className: 'text-left align-middle font-medium min-w-[200px]',
            render: function (data) { return escapeHtml(data); }
        },
        { 
            data: 'UPC Code', 
            defaultContent: '', 
            className: 'text-center align-middle font-mono text-xs text-slate-600',
            render: function (data) { return escapeHtml(data); }
        },
        { 
            data: 'Expiration Date_str', 
            defaultContent: '', 
            className: 'text-center align-middle whitespace-nowrap font-medium text-slate-700',
            render: function (data) { return escapeHtml(data); }
        },
        {
            data: 'days_remaining',
            className: 'text-right align-middle whitespace-nowrap font-medium',
            render: function (data) { return data !== null && data !== undefined ? fmtVN(data) : ''; }
        },
        {
            data: 'months_remaining',
            className: 'text-right align-middle whitespace-nowrap font-bold text-amber-700',
            render: function (data) {
                return (data !== null && data !== undefined && !isNaN(data)) ? Number(data).toFixed(1).replace('.', ',') : '';
            }
        },
        {
            data: 'On Hand',
            className: 'text-right align-middle whitespace-nowrap font-bold text-slate-800',
            render: function (data) { return fmtVN(data); }
        },
        {
            data: 'Available',
            className: 'text-right align-middle whitespace-nowrap font-semibold text-teal-800',
            render: function (data) { return fmtVN(data); }
        },
        { 
            data: 'Status', 
            defaultContent: '',
            className: 'text-center align-middle whitespace-nowrap',
            render: function (data) {
                if (!data) return '';
                const s = String(data).trim();
                const lower = s.toLowerCase();
                let label = s;
                let badgeClass = 'bg-slate-100 text-slate-700 border-slate-300';
                if (lower.includes('được xuất') || lower.includes('xuất hàng') || lower === 'đạt') {
                    badgeClass = 'bg-emerald-50 text-emerald-700 border-emerald-300';
                    if (s === 'Được xuất hàng' || lower === 'được xuất hàng') label = 'Được xuất';
                } else if (lower.includes('biệt trữ') || lower.includes('chờ kiểm')) {
                    badgeClass = 'bg-amber-50 text-amber-800 border-amber-300';
                } else if (lower.includes('chờ thủ tục')) {
                    badgeClass = 'bg-sky-50 text-sky-700 border-sky-300';
                } else if (lower.includes('xuất xử lý')) {
                    badgeClass = 'bg-purple-50 text-purple-700 border-purple-300';
                } else if (lower.includes('hỏng') || lower.includes('hủy') || lower.includes('không đạt')) {
                    badgeClass = 'bg-rose-50 text-rose-700 border-rose-300';
                }
                return `<span class="inline-block px-2 py-0.5 rounded-full text-[11px] font-semibold border ${badgeClass}">${escapeHtml(label)}</span>`;
            }
        },
        { 
            data: 'Location', 
            defaultContent: '', 
            className: 'text-left align-middle whitespace-nowrap text-xs text-slate-600',
            render: function (data) { return escapeHtml(data); }
        },
        { 
            data: 'Business Center', 
            defaultContent: '', 
            className: 'text-left align-middle whitespace-nowrap text-xs text-slate-600',
            render: function (data) { return escapeHtml(data); }
        },
        { 
            data: 'Supplier Lot Number', 
            defaultContent: '', 
            className: 'text-center align-middle font-mono text-xs whitespace-nowrap text-slate-700',
            render: function (data) { return escapeHtml(data); }
        }
    ];

    // Cấu hình DOM chuẩn: search/length ở trên, bảng cuộn ngang ở giữa, info/paging ở dưới
    const dtDomLayout = '<"flex flex-wrap justify-between items-center gap-2 mb-3"lf><"overflow-x-auto w-full border border-slate-200 rounded-lg"t><"flex flex-wrap justify-between items-center gap-2 mt-3"ip>';

    // 5. Tab 2: Hạn dùng ngắn
    async function loadShortExpiry(force = false) {
        if (dtShort) {
            if (force) {
                dtShort.ajax.reload(updateShortStats, false);
            }
            return;
        }

        dtShort = $('#table-short').DataTable({
            language: dtLanguage,
            dom: dtDomLayout,
            pageLength: 15,
            lengthMenu: [15, 25, 50, 100],
            autoWidth: false,
            ajax: {
                url: '/api/short-expiry',
                dataSrc: function (json) {
                    updateShortStats(json);
                    return json.items || [];
                }
            },
            columns: commonTableColumns,
            order: [[4, 'asc']], // Sắp xếp theo days_remaining tăng dần (hết hạn lên đầu)
            initComplete: function () {
                // Tắt gợi ý password trên ô tìm kiếm
                const input = document.querySelector('#table-short_filter input');
                if (input) { input.setAttribute('autocomplete', 'off'); input.setAttribute('data-form-type', 'other'); }
            }
        });
    }

    function updateShortStats(json) {
        if (!json) return;
        const th = json.thresholds || {};
        document.getElementById('short-exp-title').innerText = `⏰ Thuốc hạn ≤ ${json.yellow_limit || 12} tháng`;
        document.getElementById('short-exp-count').innerText = `Tổng: ${fmtVN(json.count || 0)} lô hàng | Sắp xếp theo hạn dùng gần nhất`;

        const st = json.stats || {};
        const redM = th.red_months || 3;
        const orgM = th.orange_months || 6;
        const yelM = th.yellow_months || 12;

        const tagsHtml = `
            <span class="stat-tag stat-expired">⚫ Hết hạn: <strong>${fmtVN(st.expired || 0)}</strong></span>
            <span class="stat-tag stat-red">🔴 ≤ ${redM}T: <strong>${fmtVN(st.red || 0)}</strong></span>
            <span class="stat-tag stat-orange">🟠 ≤ ${orgM}T: <strong>${fmtVN(st.orange || 0)}</strong></span>
            <span class="stat-tag stat-yellow">🟡 ≤ ${yelM}T: <strong>${fmtVN(st.yellow || 0)}</strong></span>
        `;
        document.getElementById('short-stats-tags').innerHTML = tagsHtml;
    }

    // 6. Tab 3: Chi tiết tồn kho & Bộ lọc
    async function loadFilters() {
        try {
            const res = await appFetch('/api/filters');
            if (!res.ok) return;
            const data = await res.json();

            populateSelect('filter-bc', data.business_centers || []);
            populateSelect('filter-loc', data.locations || []);
            populateSelect('filter-status', data.statuses || []);

            const alertSel = document.getElementById('filter-alert');
            const selectedAlert = alertSel.value;
            alertSel.innerHTML = '<option value="">Tất cả</option>';
            (data.alert_levels || []).forEach(item => {
                const opt = document.createElement('option');
                opt.value = item.key;
                opt.textContent = item.label;
                alertSel.appendChild(opt);
            });
            if ([...alertSel.options].some(x=>x.value===selectedAlert)) alertSel.value=selectedAlert;
        } catch (e) {
            console.error("Lỗi nạp bộ lọc:", e);
        }
    }

    function populateSelect(elemId, list) {
        const sel = document.getElementById(elemId);
        if (!sel) return;
        const selected = sel.value;
        sel.innerHTML = '<option value="">Tất cả</option>';
        list.forEach(val => {
            const opt = document.createElement('option');
            opt.value = val;
            opt.textContent = val;
            sel.appendChild(opt);
        });
        if ([...sel.options].some(x=>x.value===selected)) sel.value=selected;
    }

    async function loadDetails(force = false) {
        const bc = document.getElementById('filter-bc')?.value || '';
        const loc = document.getElementById('filter-loc')?.value || '';
        const status = document.getElementById('filter-status')?.value || '';
        const alertVal = document.getElementById('filter-alert')?.value || '';

        const currentFilterKey = `${bc}|${loc}|${status}|${alertVal}`;
        const url = `/api/details?bc=${encodeURIComponent(bc)}&loc=${encodeURIComponent(loc)}&status=${encodeURIComponent(status)}&alert=${encodeURIComponent(alertVal)}`;

        if (dtDetails) {
            if (force || currentFilterKey !== lastFilterKey) {
                lastFilterKey = currentFilterKey;
                dtDetails.ajax.url(url).load(function (json) {
                    document.getElementById('details-count-title').innerText = `📋 Danh sách tồn kho: ${fmtVN(json.count || 0)}`;
                }, false);
            }
            return;
        }

        lastFilterKey = currentFilterKey;
        dtDetails = $('#table-details').DataTable({
            language: dtLanguage,
            dom: dtDomLayout,
            pageLength: 15,
            lengthMenu: [15, 25, 50, 100],
            autoWidth: false,
            ajax: {
                url: url,
                dataSrc: function (json) {
                    document.getElementById('details-count-title').innerText = `📋 Danh sách tồn kho: ${fmtVN(json.count || 0)}`;
                    return json.items || [];
                }
            },
            columns: commonTableColumns,
            order: [], // Giữ thứ tự gốc của file Excel
            initComplete: function () {
                // Tắt gợi ý password trên ô tìm kiếm
                const input = document.querySelector('#table-details_filter input');
                if (input) { input.setAttribute('autocomplete', 'off'); input.setAttribute('data-form-type', 'other'); }
            }
        });
    }

    // Đặt lại toàn bộ bộ lọc về trạng thái ban đầu
    function clearFilters() {
        const bc = document.getElementById('filter-bc');
        const loc = document.getElementById('filter-loc');
        const status = document.getElementById('filter-status');
        const alertVal = document.getElementById('filter-alert');

        if (bc) bc.value = '';
        if (loc) loc.value = '';
        if (status) status.value = '';
        if (alertVal) alertVal.value = '';

        if (dtDetails) {
            dtDetails.search('');
            const searchInput = document.querySelector('#table-details_filter input');
            if (searchInput) searchInput.value = '';
        }

        loadDetails(true);
        showToast('Đã đặt lại tất cả bộ lọc về mặc định.', 'info', 2000);
    }

    // 7. Xuất Excel với hiệu ứng nút bấm, spinner và Toast thông báo
    async function exportExcel(type) {
        const btns = document.querySelectorAll(`button[onclick*="exportExcel('${type}')"], button[onclick*='exportExcel("${type}")']`);
        const btn = btns.length > 0 ? btns[0] : null;
        const originalHtml = btn ? btn.innerHTML : '';

        if (btn) {
            btn.disabled = true;
            btn.innerHTML = `
                <svg class="animate-spin -ml-1 mr-2 h-4 w-4 text-white inline-block" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                    <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
                    <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                </svg>
                <span>Đang xuất Excel...</span>
            `;
        }

        showToast('Hệ thống đang trích xuất dữ liệu ra file Excel...', 'info', 3000);

        try {
            let url = `/api/export?type=${type}`;
            if (type === 'all') {
                const bc = document.getElementById('filter-bc')?.value || '';
                const loc = document.getElementById('filter-loc')?.value || '';
                const status = document.getElementById('filter-status')?.value || '';
                const alertVal = document.getElementById('filter-alert')?.value || '';
                url += `&bc=${encodeURIComponent(bc)}&loc=${encodeURIComponent(loc)}&status=${encodeURIComponent(status)}&alert=${encodeURIComponent(alertVal)}`;
            }

            const res = await appFetch(url);
            if (!res.ok) {
                const errData = await res.json().catch(() => ({ detail: 'Không thể xuất file' }));
                showToast(errData.detail || 'Không thể xuất file Excel!', 'error');
                return;
            }

            const blob = await res.blob();
            const disposition = res.headers.get('content-disposition');
            let filename = `CPC1_Xuat_Ton_Kho_${Date.now()}.xlsx`;
            if (disposition && disposition.indexOf('filename=') !== -1) {
                const matches = /filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/.exec(disposition);
                if (matches != null && matches[1]) {
                    filename = matches[1].replace(/['"]/g, '');
                }
            }

            const downloadUrl = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.style.display = 'none';
            a.href = downloadUrl;
            a.download = decodeURIComponent(filename);
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(downloadUrl);
            a.remove();

            showToast('Xuất file Excel thành công!', 'success');
        } catch (e) {
            console.error('Lỗi khi xuất file:', e);
            showToast('Lỗi mạng trong quá trình tải file Excel!', 'error');
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = originalHtml;
            }
        }
    }

    // 8. Tab 4: Cài đặt & Bảo mật
    async function unlockSettings() {
        const pwd = document.getElementById('admin-pwd').value;
        const errElem = document.getElementById('auth-error');
        errElem.classList.add('hidden');

        try {
            const res = await appFetch('/api/auth/unlock', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ password: pwd })
            });
            const data = await res.json();
            if (data.success && data.role === 'admin') {
                currentRole = 'admin';
                document.getElementById('settings-locked').classList.add('hidden');
                document.getElementById('settings-unlocked').classList.remove('hidden');
                document.getElementById('admin-pwd').value = '';
                loadSettings();
            } else {
                errElem.textContent = data.message || 'Mật khẩu không chính xác!';
                errElem.classList.remove('hidden');
            }
        } catch (e) {
            alert('Lỗi kết nối máy chủ!');
        }
    }

    async function lockSettings() {
        try {
            const res = await appFetch('/api/auth/lock', {method:'POST', credentials:'same-origin', cache:'no-store'});
            if (res.ok || res.status === 401) {
                try { localStorage.removeItem('admin_token'); } catch (_) {}
                location.replace('/login');
                return;
            }
            showToast('Không thể đăng xuất. Vui lòng thử lại.', 'error');
        } catch (_) {
            showToast('Không thể kết nối máy chủ để đăng xuất.', 'error');
        }
    }

    function toggleEmailMode() {
        const mode = document.getElementById('email-mode').value;
        document.getElementById('panel-webhook').classList.add('hidden');
        document.getElementById('panel-gmail-api').classList.add('hidden');

        if (mode === 'google_sheets_webhook') {
            document.getElementById('panel-webhook').classList.remove('hidden');
        } else if (mode === 'gmail_api') {
            document.getElementById('panel-gmail-api').classList.remove('hidden');
        }
    }

    function toggleScheduleFreq() {
        const fetchFreq = document.getElementById('sch-fetch-freq')?.value || 'daily';
        const wrapFetchTimes = document.getElementById('wrap-fetch-times');
        const wrapFetchDay = document.getElementById('wrap-fetch-day');
        const wrapFetchTime2 = document.getElementById('wrap-fetch-time-2');
        const wrapFetchTime3 = document.getElementById('wrap-fetch-time-3');

        if (fetchFreq === 'hourly') {
            // Hàng giờ: ẩn tất cả khung giờ + ngày
            if (wrapFetchTimes) wrapFetchTimes.classList.add('hidden');
            if (wrapFetchDay) wrapFetchDay.classList.add('hidden');
        } else if (fetchFreq === 'weekly') {
            // Hàng tuần: hiện ngày, chỉ 1 khung giờ
            if (wrapFetchTimes) wrapFetchTimes.classList.remove('hidden');
            if (wrapFetchDay) wrapFetchDay.classList.remove('hidden');
            if (wrapFetchTime2) wrapFetchTime2.classList.add('hidden');
            if (wrapFetchTime3) wrapFetchTime3.classList.add('hidden');
        } else {
            // Hàng ngày: hiện tất cả khung giờ, ẩn ngày
            if (wrapFetchTimes) wrapFetchTimes.classList.remove('hidden');
            if (wrapFetchDay) wrapFetchDay.classList.add('hidden');
            if (wrapFetchTime2) wrapFetchTime2.classList.remove('hidden');
            if (wrapFetchTime3) wrapFetchTime3.classList.remove('hidden');
        }

        const emailFreq = document.getElementById('sch-email-freq')?.value || 'daily';
        const wrapEmailDay = document.getElementById('wrap-email-day');
        if (wrapEmailDay) {
            if (emailFreq === 'weekly') {
                wrapEmailDay.classList.remove('hidden');
            } else {
                wrapEmailDay.classList.add('hidden');
            }
        }
    }

    async function loadSettings() {
        try {
            const res = await appFetch('/api/settings', { headers: authHeaders() });
            if (!res.ok) return;
            const resData = await res.json();
            const cfg = resData.settings || {};

            // 1. NetSuite
            const ns = cfg.netsuite || {};
            document.getElementById('ns-email').value = ns.email || '';
            document.getElementById('ns-pwd').value = ns.password || '';
            document.getElementById('ns-url').value = ns.url || '';

            // 2. Ngưỡng
            const th = cfg.thresholds || {};
            document.getElementById('th-red').value = th.red_months || 3;
            document.getElementById('th-orange').value = th.orange_months || 6;
            document.getElementById('th-yellow').value = th.yellow_months || 12;

            // 3. Email
            const em = cfg.email || {};
            const gApi = em.gmail_api || {};
            document.getElementById('email-mode').value = em.mode || 'google_sheets_webhook';
            document.getElementById('email-sender').value = em.sender_email || 'autocpc1@gmail.com';
            document.getElementById('email-webhook-url').value = em.google_sheets_webhook_url || '';
            document.getElementById('email-client-id').value = gApi.client_id || '';
            document.getElementById('email-client-secret').value = gApi.client_secret || '';
            document.getElementById('email-refresh-token').value = gApi.refresh_token || '';
            document.getElementById('email-dashboard-url').value = em.dashboard_url || 'https://han.kdcpc1.com';
            document.getElementById('email-subject').value = em.subject_template || '[CPC1] Cảnh báo hạn dùng thuốc - {date}';
            document.getElementById('email-recipients').value = (em.recipients || []).join('\n');

            toggleEmailMode();

            // 4. Lịch trình
            const sch = cfg.schedule || {};
            const df = sch.data_fetch || {};
            document.getElementById('sch-fetch-enabled').checked = df.enabled || false;
            document.getElementById('sch-fetch-freq').value = df.frequency || 'daily';
            const dfTimes = Array.isArray(df.times) ? df.times : [df.time || '06:00'];
            document.getElementById('sch-fetch-time').value = dfTimes[0] || '06:00';
            document.getElementById('sch-fetch-time-2').value = dfTimes[1] || '';
            document.getElementById('sch-fetch-time-3').value = dfTimes[2] || '';
            document.getElementById('sch-fetch-day').value = df.day_of_week || 'monday';

            const es = sch.email_send || {};
            document.getElementById('sch-email-enabled').checked = es.enabled || false;
            document.getElementById('sch-email-freq').value = es.frequency || 'daily';
            document.getElementById('sch-email-time').value = es.time || '07:00';
            document.getElementById('sch-email-day').value = es.day_of_week || 'monday';

            toggleScheduleFreq();

            // Nạp lịch sử
            loadSchedulerLog();
        } catch (e) {
            console.error("Lỗi nạp cài đặt:", e);
        }
    }

    async function loadSchedulerLog() {
        try {
            const res = await appFetch('/api/scheduler/log');
            if (!res.ok) return;
            const data = await res.json();
            const logs = data.log || [];
            const tbody = document.getElementById('log-body');

            if (logs.length === 0) {
                tbody.innerHTML = '<tr><td colspan="4" class="p-2 text-center text-slate-400">Chưa có lịch sử thực thi.</td></tr>';
                return;
            }

            tbody.innerHTML = logs.slice(-10).reverse().map(l => {
                const safeTs = escapeHtml(l.timestamp || '');
                const safeType = escapeHtml(l.task_type || '');
                const safeStatus = escapeHtml(l.status || '');
                const safeMsg = escapeHtml(l.message || '');
                const statusColor = l.status === 'Thành công' ? 'text-emerald-600' : 'text-red-600';
                return `
                    <tr class="border-b hover:bg-slate-50">
                        <td class="p-2 text-slate-500 whitespace-nowrap">${safeTs}</td>
                        <td class="p-2 font-medium">${safeType}</td>
                        <td class="p-2 font-semibold ${statusColor}">${safeStatus}</td>
                        <td class="p-2 text-slate-600">${safeMsg}</td>
                    </tr>
                `;
            }).join('');
        } catch (e) {
            console.error("Lỗi đọc scheduler log:", e);
        }
    }

    async function saveSettings() {
        const redM = parseInt(document.getElementById('th-red').value) || 3;
        const orgM = parseInt(document.getElementById('th-orange').value) || 6;
        const yelM = parseInt(document.getElementById('th-yellow').value) || 12;

        if (redM >= orgM || orgM >= yelM) {
            showToast('Ngưỡng cảnh báo phải tăng dần: Đỏ < Cam < Vàng!', 'warning');
            return;
        }

        const fetchTimes = [
            document.getElementById('sch-fetch-time').value.trim(),
            document.getElementById('sch-fetch-time-2').value.trim(),
            document.getElementById('sch-fetch-time-3').value.trim()
        ].filter(Boolean);

        const payload = {
            netsuite: {
                email: document.getElementById('ns-email').value.trim(),
                password: document.getElementById('ns-pwd').value.trim(),
                url: document.getElementById('ns-url').value.trim()
            },
            thresholds: {
                red_months: redM,
                orange_months: orgM,
                yellow_months: yelM
            },
            email: {
                mode: document.getElementById('email-mode').value,
                sender_email: document.getElementById('email-sender').value.trim(),
                google_sheets_webhook_url: document.getElementById('email-webhook-url').value.trim(),
                dashboard_url: document.getElementById('email-dashboard-url').value.trim(),
                gmail_api: {
                    client_id: document.getElementById('email-client-id').value.trim(),
                    client_secret: document.getElementById('email-client-secret').value.trim(),
                    refresh_token: document.getElementById('email-refresh-token').value.trim()
                },
                recipients: document.getElementById('email-recipients').value.split('\n').map(e => e.trim()).filter(e => e),
                subject_template: document.getElementById('email-subject').value.trim()
            },
            schedule: {
                data_fetch: {
                    enabled: document.getElementById('sch-fetch-enabled').checked,
                    frequency: document.getElementById('sch-fetch-freq').value,
                    time: fetchTimes[0] || '06:00',
                    times: fetchTimes.length > 0 ? fetchTimes : ['06:00'],
                    day_of_week: document.getElementById('sch-fetch-day').value
                },
                email_send: {
                    enabled: document.getElementById('sch-email-enabled').checked,
                    frequency: document.getElementById('sch-email-freq').value,
                    time: document.getElementById('sch-email-time').value,
                    day_of_week: document.getElementById('sch-email-day').value
                }
            }
        };

        const newAdminPwd = document.getElementById('admin-new-pwd').value.trim();
        if (newAdminPwd) {
            payload.admin_password = newAdminPwd;
        }

        try {
            const btn = document.getElementById('btn-save-settings');
            btn.disabled = true;
            btn.innerText = '⏳ Đang lưu...';

            const res = await appFetch('/api/settings', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', ...authHeaders() },
                body: JSON.stringify(payload)
            });
            const data = await res.json();
            btn.disabled = false;
            btn.innerText = '💾 Lưu tất cả cài đặt';

            if (data.success) {
                showToast(data.message, 'success');
                document.getElementById('admin-new-pwd').value = '';
                loadSettings();
                loadOverview(true);
                if (dtShort) dtShort.ajax.reload(updateShortStats,false);
                if (dtDetails) loadFilters().then(() => loadDetails(true));
            } else {
                showToast(data.message || 'Không thể lưu cài đặt.', 'error');
            }
        } catch (e) {
            const btn = document.getElementById('btn-save-settings');
            if (btn) {
                btn.disabled = false;
                btn.innerText = '💾 Lưu tất cả cài đặt';
            }
            showToast('Lỗi kết nối máy chủ!', 'error');
        }
    }

    async function resetSettings() {
        if (!confirm('Bạn có chắc chắn muốn khôi phục cài đặt mặc định?')) return;
        try {
            const res = await appFetch('/api/settings/reset', {
                method: 'POST',
                headers: authHeaders()
            });
            const data = await res.json();
            if (data.success) {
                showToast(data.message, 'success');
                loadSettings();
                loadOverview();
            } else {
                showToast(data.message || 'Khôi phục cài đặt thất bại!', 'error');
            }
        } catch (e) {
            showToast('Lỗi kết nối máy chủ!', 'error');
        }
    }

    async function testLogin() {
        const email = document.getElementById('ns-email').value.trim();
        const pwd = document.getElementById('ns-pwd').value.trim();
        const url = document.getElementById('ns-url').value.trim();

        if (!email || !pwd) {
            showToast('Vui lòng nhập email và mật khẩu NetSuite!', 'warning');
            return;
        }

        const statusElem = document.getElementById('scraper-status');
        const btn = document.getElementById('btn-test-login');
        btn.disabled = true;
        statusElem.innerText = '⏳ Đang thử đăng nhập NetSuite...';

        try {
            const res = await appFetch('/api/scraper/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', ...authHeaders() },
                body: JSON.stringify({ email, password: pwd, url })
            });
            const data = await res.json();
            btn.disabled = false;
            statusElem.innerText = data.success ? '✅ ' + data.message : '❌ ' + data.message;
            showToast(data.message, data.success ? 'success' : 'error');
        } catch (e) {
            btn.disabled = false;
            statusElem.innerText = '❌ Lỗi kết nối';
            showToast('Lỗi kết nối máy chủ!', 'error');
        }
    }

    async function fetchData() {
        const email = document.getElementById('ns-email').value.trim();
        const pwd = document.getElementById('ns-pwd').value.trim();
        const url = document.getElementById('ns-url').value.trim();

        if (!email || !pwd) {
            showToast('Vui lòng nhập email và mật khẩu NetSuite!', 'warning');
            return;
        }

        const statusElem = document.getElementById('scraper-status');
        const btn = document.getElementById('btn-fetch-now');
        btn.disabled = true;
        statusElem.innerText = '⏳ Đang cào dữ liệu từ NetSuite (có thể mất 1-2 phút)...';

        try {
            const res = await appFetch('/api/scraper/fetch', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', ...authHeaders() },
                body: JSON.stringify({ netsuite: { email, password: pwd, url } })
            });
            const data = await res.json();
            btn.disabled = false;
            statusElem.innerText = data.success ? '✅ ' + data.message : '❌ ' + data.message;
            showToast(data.message, data.success ? 'success' : 'error');

            if (data.success) {
                overviewLoaded = false;
                loadOverview(true);
                if (dtShort) dtShort.ajax.reload(updateShortStats, false);
                if (dtDetails) loadFilters().then(() => loadDetails(true));
            }
        } catch (e) {
            btn.disabled = false;
            statusElem.innerText = '❌ Lỗi kết nối';
            showToast('Lỗi kết nối máy chủ!', 'error');
        }
    }

    async function sendTestEmail() {
        const statusElem = document.getElementById('email-status');
        const btn = document.getElementById('btn-test-email');
        btn.disabled = true;
        statusElem.innerText = '⏳ Đang gửi email test...';

        const payload = {
            email: {
                mode: document.getElementById('email-mode').value,
                sender_email: document.getElementById('email-sender').value.trim(),
                google_sheets_webhook_url: document.getElementById('email-webhook-url').value.trim(),
                dashboard_url: document.getElementById('email-dashboard-url').value.trim(),
                gmail_api: {
                    client_id: document.getElementById('email-client-id').value.trim(),
                    client_secret: document.getElementById('email-client-secret').value.trim(),
                    refresh_token: document.getElementById('email-refresh-token').value.trim()
                },
                recipients: document.getElementById('email-recipients').value.split('\n').map(e => e.trim()).filter(e => e),
                subject_template: document.getElementById('email-subject').value.trim()
            },
            thresholds: {
                red_months: parseInt(document.getElementById('th-red').value) || 3,
                orange_months: parseInt(document.getElementById('th-orange').value) || 6,
                yellow_months: parseInt(document.getElementById('th-yellow').value) || 12
            }
        };

        try {
            const res = await appFetch('/api/email/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', ...authHeaders() },
                body: JSON.stringify(payload)
            });
            const data = await res.json();
            btn.disabled = false;
            statusElem.innerText = data.success ? '✅ ' + data.message : '❌ ' + data.message;
            showToast(data.message, data.success ? 'success' : 'error');
        } catch (e) {
            btn.disabled = false;
            statusElem.innerText = '❌ Lỗi kết nối';
            showToast('Lỗi kết nối máy chủ!', 'error');
        }
    }

    // ─── Quản lý Upload File Excel & Làm mới nhanh dữ liệu ───────────────────────
    let selectedUploadFile = null;

    function openUploadModal() {
        if (currentRole !== 'admin') { showToast('Chỉ quản trị viên được tải file.', 'warning'); return; }
        clearSelectedFile();
        const modal = document.getElementById('modal-upload');
        if (modal) modal.classList.remove('hidden');
    }

    function closeUploadModal() {
        const modal = document.getElementById('modal-upload');
        if (modal) modal.classList.add('hidden');
        clearSelectedFile();
    }

    function handleFileSelect(files) {
        if (!files || files.length === 0) return;
        const file = files[0];
        const ext = file.name.split('.').pop().toLowerCase();
        if (!['xlsx', 'xls'].includes(ext)) {
            showToast('Chỉ chấp nhận file định dạng Excel (.xlsx, .xls)!', 'error');
            return;
        }
        if (file.size > 25 * 1024 * 1024) {
            showToast('Dung lượng file vượt quá giới hạn 25MB!', 'error');
            return;
        }

        selectedUploadFile = file;
        const nameEl = document.getElementById('file-name');
        const sizeEl = document.getElementById('file-size');
        const previewEl = document.getElementById('file-preview');
        const btnSubmit = document.getElementById('btn-submit-upload');

        if (nameEl) nameEl.innerText = file.name;
        if (sizeEl) {
            const sizeKB = (file.size / 1024).toFixed(1);
            sizeEl.innerText = Number(sizeKB) > 1024 ? (Number(sizeKB) / 1024).toFixed(2) + ' MB' : sizeKB + ' KB';
        }
        if (previewEl) previewEl.classList.remove('hidden');
        if (btnSubmit) btnSubmit.disabled = false;
    }

    function clearSelectedFile(event) {
        if (event) event.stopPropagation();
        selectedUploadFile = null;
        const fileInput = document.getElementById('file-input');
        if (fileInput) fileInput.value = '';
        const previewEl = document.getElementById('file-preview');
        if (previewEl) previewEl.classList.add('hidden');
        const btnSubmit = document.getElementById('btn-submit-upload');
        if (btnSubmit) btnSubmit.disabled = true;
        const progressEl = document.getElementById('upload-progress');
        if (progressEl) progressEl.classList.add('hidden');
    }

    async function uploadExcelFile() {
        if (!selectedUploadFile) {
            showToast('Vui lòng chọn một file Excel trước khi tải lên!', 'warning');
            return;
        }

        const btnSubmit = document.getElementById('btn-submit-upload');
        const progressEl = document.getElementById('upload-progress');

        if (btnSubmit) btnSubmit.disabled = true;
        if (progressEl) progressEl.classList.remove('hidden');

        const formData = new FormData();
        formData.append('file', selectedUploadFile);
        if (selectedUploadFile.lastModified) {
            formData.append('last_modified', selectedUploadFile.lastModified);
        }

        try {
            const res = await appFetch('/api/data/upload', {
                method: 'POST',
                body: formData
            });

            const data = await res.json();
            if (res.ok && data.success) {
                showToast(data.message || 'Đã tải lên file thành công!', 'success');
                closeUploadModal();
                overviewLoaded = false;
                loadOverview(true);
                if (dtShort) dtShort.ajax.reload(updateShortStats, false);
                if (dtDetails) loadFilters().then(() => loadDetails(true));
            } else {
                showToast(data.detail || data.message || 'Tải file thất bại!', 'error');
            }
        } catch (err) {
            console.error('Upload error:', err);
            showToast('Lỗi kết nối máy chủ trong quá trình tải file!', 'error');
        } finally {
            if (btnSubmit) btnSubmit.disabled = false;
            if (progressEl) progressEl.classList.add('hidden');
        }
    }

    async function refreshData() {
        const btn = document.getElementById('btn-quick-refresh');
        const icon = document.getElementById('refresh-icon');
        if (btn) btn.disabled = true;
        if (icon) icon.classList.add('animate-spin');

        try {
            const res = await appFetch('/api/data/refresh', { method: 'POST' });
            const data = await res.json();
            if (data.success) {
                showToast(data.message, 'success');
                overviewLoaded = false;
                loadOverview(true);
                if (dtShort) dtShort.ajax.reload(updateShortStats, false);
                if (dtDetails) loadFilters().then(() => loadDetails(true));
            } else {
                showToast(data.message, 'warning');
            }
        } catch (e) {
            showToast('Lỗi kết nối khi làm mới dữ liệu!', 'error');
        } finally {
            if (btn) btn.disabled = false;
            if (icon) icon.classList.remove('animate-spin');
        }
    }

    // 9. Khởi tạo ứng dụng
    async function init() {
        localStorage.removeItem('admin_token');
        try {
            const response = await appFetch('/api/auth/status');
            if (!response.ok) { location.replace('/login'); return; }
            currentRole = (await response.json()).role;
        } catch (e) { location.replace('/login'); return; }
        switchTab('overview');
        loadFilters();
        $(document).ajaxError(function (_, xhr) { if (xhr.status === 401) location.replace('/login'); });
        const refreshVisible = () => {
            if (document.hidden) return;
            if (document.getElementById('tab-overview')?.classList.contains('active')) loadOverview(true);
            if (document.getElementById('tab-short-expiry')?.classList.contains('active')) loadShortExpiry(true);
            if (document.getElementById('tab-details')?.classList.contains('active')) loadFilters().then(() => loadDetails(true));
        };
        document.addEventListener('visibilitychange', refreshVisible);
        setInterval(refreshVisible, 5 * 60 * 1000);

        if (currentRole === 'admin') {
            document.getElementById('settings-locked')?.classList.add('hidden');
            document.getElementById('settings-unlocked')?.classList.remove('hidden');
        }

        // Bắt sự kiện phím Enter trong ô mật khẩu admin


        // Bắt sự kiện Drag & Drop cho Upload Modal Dropzone
        const dropzone = document.getElementById('dropzone');
        if (dropzone) {
            ['dragenter', 'dragover'].forEach(eventName => {
                dropzone.addEventListener(eventName, (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    dropzone.classList.add('border-teal-500', 'bg-teal-100/50');
                }, false);
            });

            ['dragleave', 'drop'].forEach(eventName => {
                dropzone.addEventListener(eventName, (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    dropzone.classList.remove('border-teal-500', 'bg-teal-100/50');
                }, false);
            });

            dropzone.addEventListener('drop', (e) => {
                const dt = e.dataTransfer;
                if (dt && dt.files) {
                    handleFileSelect(dt.files);
                }
            }, false);
        }
    }

    // Toggle hiển thị bộ lọc tìm kiếm trên thiết bị di động
    function toggleMobileFilters() {
        const panel = document.getElementById('panel-details-filters');
        const arrow = document.getElementById('toggle-filter-arrow');
        if (!panel) return;
        panel.classList.toggle('hidden');
        if (arrow) {
            arrow.innerText = panel.classList.contains('hidden') ? '▼' : '▲';
        }
    }

    // Sao chép mã nguồn Google Apps Script vào clipboard
    function copyGasCode() {
        const codeBlock = document.getElementById('gas-code-block');
        const btnText = document.getElementById('btn-copy-gas-text');
        if (!codeBlock) return;

        const text = codeBlock.innerText;
        navigator.clipboard.writeText(text).then(function () {
            if (btnText) {
                const oldText = btnText.innerText;
                btnText.innerText = '✅ Đã chép!';
                setTimeout(function () {
                    btnText.innerText = oldText;
                }, 2000);
            }
        }).catch(function (err) {
            console.error('Không thể chép mã:', err);
        });
    }

    // Tự động chạy khi DOM sẵn sàng
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    // Debounce helper — gom nhiều lần gọi liên tiếp thành 1 lần duy nhất
    let _filterTimer = null;
    function debouncedLoadDetails() {
        clearTimeout(_filterTimer);
        _filterTimer = setTimeout(() => loadDetails(), 300);
    }

    // Public API
    return {
        switchTab,
        loadOverview,
        loadShortExpiry,
        loadDetails,
        debouncedLoadDetails,
        clearFilters,
        exportExcel,
        unlockSettings,
        lockSettings,
        toggleEmailMode,
        toggleScheduleFreq,
        toggleMobileFilters,
        copyGasCode,
        saveSettings,
        resetSettings,
        testLogin,
        fetchData,
        sendTestEmail,
        openUploadModal,
        closeUploadModal,
        handleFileSelect,
        clearSelectedFile,
        uploadExcelFile,
        refreshData,
        showToast
    };
})();
