(() => {
    'use strict';
    const app = document.getElementById('admin-chat-app');
    if (!app) return;
    const initial = JSON.parse(document.getElementById('chatbot-initial-data').textContent);
    const byId = id => document.getElementById(id);
    const list = byId('chatbot-conv-list');
    const items = byId('chatbot-conv-items');
    const search = byId('chatbot-search');
    const listState = byId('chatbot-list-state');
    const threadState = byId('chatbot-thread-state');
    const header = byId('chatbot-thread-header');
    const body = byId('chatbot-thread-body');
    const thread = app.querySelector('.admin-chat-thread');
    const more = byId('chatbot-load-more');
    const listRetry = byId('chatbot-list-retry');
    const detailRetry = byId('chatbot-detail-retry');
    const login = byId('chatbot-login');
    const filters = [...app.querySelectorAll('[data-status]')];
    const state = { q: initial.q, status: initial.status, offset: 0, hasMore: false,
        selected: initial.detail?.id ?? null, seen: new Set(), listVersion: 0, detailVersion: 0,
        loading: false, pendingReset: false, failed: false, expired: false };
    let listController, detailController, debounceTimer, observer;

    function node(tag, className, text) {
        const result = document.createElement(tag);
        if (className) result.className = className;
        if (text !== undefined) result.textContent = String(text);
        return result;
    }
    function time(value) {
        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('vi-VN');
    }
    function relativeTime(value) {
        const delta = (new Date(value).getTime() - Date.now()) / 1000;
        if (!Number.isFinite(delta)) return '—';
        const unit = Math.abs(delta) < 3600 ? 'minute' : Math.abs(delta) < 86400 ? 'hour' : 'day';
        const divisor = { minute: 60, hour: 3600, day: 86400 }[unit];
        return new Intl.RelativeTimeFormat('vi', { numeric: 'auto' }).format(Math.round(delta / divisor), unit);
    }
    function money(value) {
        return value !== null && value !== undefined && Number.isFinite(Number(value))
            ? `${Number(value).toLocaleString('vi-VN')} đ` : 'Chưa có giá';
    }
    function json(value) { return JSON.stringify(value, null, 2); }
    function disclosure(label, content) {
        const details = node('details', 'admin-chat-details');
        details.append(node('summary', '', label), content);
        return details;
    }
    function detailUrl(id) { return app.dataset.detailUrl.replace(/0\/$/, `${id}/`); }
    function markSelected() {
        for (const button of items.querySelectorAll('[data-conversation-id]')) {
            const active = Number(button.dataset.conversationId) === state.selected;
            button.classList.toggle('is-active', active);
            button.setAttribute('aria-pressed', String(active));
        }
    }
    function syncFilters() {
        search.value = state.q;
        for (const button of filters) button.setAttribute('aria-pressed', String(button.dataset.status === state.status));
    }
    function updateUrl(push = false) {
        const url = new URL(app.dataset.pageUrl, location.origin);
        if (state.q) url.searchParams.set('q', state.q);
        if (state.status !== 'all') url.searchParams.set('status', state.status);
        if (state.selected) url.searchParams.set('conv', state.selected);
        if (url.href !== location.href) history[push ? 'pushState' : 'replaceState']({}, '', url);
    }
    async function request(url, signal) {
        const response = await fetch(url, { signal, headers: { Accept: 'application/json' }, credentials: 'same-origin', cache: 'no-store' });
        if (response.redirected) {
            state.expired = true;
            byId('chatbot-session-notice').hidden = false;
            listController?.abort();
            detailController?.abort();
            listState.textContent = 'Phiên quản trị đã hết hạn.';
            threadState.textContent = 'Vui lòng đăng nhập quản trị để tiếp tục.';
            // Only allow the local admin-login redirect to become a link.
            const target = new URL(response.url);
            if (target.origin === location.origin && target.pathname.endsWith('/admin-dashboard/login/')) {
                login.href = target.href;
                login.hidden = false;
            }
            throw new Error('Phiên quản trị đã hết hạn.');
        }
        if (!response.ok) throw new Error(response.status === 404 ? 'Hội thoại không còn tồn tại.' : 'Không tải được dữ liệu. Vui lòng thử lại.');
        if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('Phản hồi không hợp lệ. Vui lòng tải lại trang.');
        return response.json();
    }
    function appendItems(data) {
        for (const item of data.items) {
            if (state.seen.has(item.id)) continue;
            state.seen.add(item.id);
            const guest = !item.owner.user_id;
            const name = guest ? `Guest · ${item.owner.session_id.slice(0, 12) || '#' + item.id}` : item.owner.name;
            const button = node('button', 'admin-chat-item');
            button.type = 'button';
            button.dataset.conversationId = item.id;
            button.title = `${name} · #${item.id}`;
            const copy = node('span', 'admin-chat-item-copy');
            const top = node('span', 'admin-chat-item-top');
            const timestamp = node('time', '', relativeTime(item.updated_at));
            timestamp.dateTime = item.updated_at;
            timestamp.title = time(item.updated_at);
            top.append(node('span', 'admin-chat-item-name', name), timestamp);
            copy.append(top, node('span', 'admin-chat-preview', item.preview || item.title || 'Chưa có nội dung'));
            if (item.has_blocked) copy.append(node('span', 'admin-chat-badge', 'Guardrail'));
            button.append(node('span', 'admin-chat-avatar', guest ? 'K' : Array.from(name)[0]?.toUpperCase() || '?'), copy);
            button.addEventListener('click', () => selectConversation(item.id, true));
            items.append(button);
        }
        state.offset = data.next_offset;
        state.hasMore = data.has_more;
        byId('chatbot-list-count').textContent = `${data.total} hội thoại`;
        listState.textContent = data.total === 0 ? 'Không tìm thấy hội thoại.' : !state.hasMore ? 'Đã tải hết hội thoại.' : '';
        more.hidden = !state.hasMore;
        markSelected();
    }
    function checkSentinel() {
        if (!observer || state.loading || state.failed || state.pendingReset || !state.hasMore || state.expired) return;
        const sentinel = byId('chatbot-scroll-sentinel').getBoundingClientRect();
        const bounds = list.getBoundingClientRect();
        if (bounds.height && sentinel.top < bounds.bottom + 120) loadList();
    }
    async function loadList() {
        if (state.loading || state.pendingReset || state.expired || !state.hasMore) return;
        const version = state.listVersion;
        state.loading = true;
        state.failed = false;
        listRetry.hidden = true;
        more.disabled = true;
        list.setAttribute('aria-busy', 'true');
        listState.textContent = 'Đang tải hội thoại…';
        listController = new AbortController();
        const url = new URL(app.dataset.listUrl, location.origin);
        url.search = new URLSearchParams({ q: state.q, status: state.status, offset: state.offset, limit: 20 });
        try {
            const data = await request(url, listController.signal);
            if (version === state.listVersion) appendItems(data);
        } catch (error) {
            if (version !== state.listVersion || error.name === 'AbortError') return;
            state.failed = true;
            listState.textContent = error.message;
            listRetry.hidden = state.expired;
        } finally {
            if (version === state.listVersion) {
                state.loading = false;
                more.disabled = false;
                list.setAttribute('aria-busy', 'false');
                requestAnimationFrame(checkSentinel);
            }
        }
    }
    function resetList() {
        clearTimeout(debounceTimer);
        state.listVersion++;
        listController?.abort();
        state.loading = false;
        state.pendingReset = false;
        state.failed = false;
        state.q = search.value.trim();
        state.offset = 0;
        state.hasMore = true;
        state.seen.clear();
        items.replaceChildren();
        list.scrollTop = 0;
        syncFilters();
        updateUrl();
        loadList();
    }
    function renderAI(log) {
        const dl = node('dl', 'admin-chat-metrics');
        const intent = log._ml_purchase_intent;
        const pct = intent?.purchase_probability_pct;
        const metrics = [
            ['Trạng thái', log.status], ['Intent ML', intent?.available === true && typeof pct === 'number' ? `${pct}%` : 'Chưa có dữ liệu'],
            ['Fast-Path', log.fast_path ? 'Có' : 'Không'], ['Tools', log.tool_calls.map(call => call.name || '—').join(', ') || 'Không'],
            ['Latency', log.latency_ms == null ? null : `${log.latency_ms} ms`], ['Vòng lặp', log.loop_rounds],
            ['Prompt tokens', log.prompt_tokens], ['Completion tokens', log.completion_tokens],
            ['Model', [log.provider, log.model_name].filter(Boolean).join(' / ') || null],
        ];
        for (const [key, value] of metrics) dl.append(node('dt', '', key), node('dd', '', value ?? 'Chưa có dữ liệu'));
        const content = node('div');
        content.append(dl, disclosure('Alias và snapshot ML', node('pre', '', json(log.resolved_aliases))),
            disclosure('Dữ liệu tools', node('pre', '', json(log.tool_calls))));
        return disclosure('Chi tiết AI', content);
    }
    function renderComparison(comparison) {
        const content = node('div', 'admin-chat-compare-scroll');
        if (comparison && typeof comparison === 'object' && !Array.isArray(comparison)) {
            const products = Array.isArray(comparison.products) ? comparison.products : [];
            const rows = [comparison.price_row, ...(Array.isArray(comparison.rows_different) ? comparison.rows_different : []),
                ...(Array.isArray(comparison.rows_same) ? comparison.rows_same : [])].filter(row => row && typeof row === 'object');
            if (products.length && rows.length) {
                const table = node('table', 'admin-chat-compare');
                const thead = node('thead');
                const heading = node('tr');
                heading.append(node('th', '', 'Thuộc tính'));
                for (const product of products) heading.append(node('th', '', product?.name || 'Sản phẩm'));
                thead.append(heading);
                const tbody = node('tbody');
                for (const row of rows) {
                    const tr = node('tr');
                    tr.append(node('th', '', row.group_name || '—'));
                    for (const value of Array.isArray(row.values) ? row.values : []) tr.append(node('td', '', row.group_slug === 'price' ? money(value) : value ?? '—'));
                    tbody.append(tr);
                }
                table.append(thead, tbody);
                content.append(table);
            } else content.append(node('pre', '', json(comparison)));
        } else content.append(node('pre', '', json(comparison)));
        return disclosure('So sánh sản phẩm', content);
    }
    function renderDetail(data) {
        header.replaceChildren();
        body.replaceChildren();
        threadState.textContent = '';
        detailRetry.hidden = true;
        if (!data) {
            threadState.textContent = 'Chọn một hội thoại để xem lịch sử.';
            return;
        }
        const title = node('h3', '', data.owner.name);
        header.append(title);
        if (data.owner.customer_url) {
            const link = node('a', 'admin-chat-text-button', 'Xem khách hàng');
            link.href = data.owner.customer_url;
            title.append(' ', link);
        }
        if (data.owner.email) header.append(node('p', '', data.owner.email));
        const session = node('p', '', `Session: ${data.owner.session_id || 'Không có'} `);
        if (data.owner.session_id) {
            const copy = node('button', 'admin-chat-text-button', 'Sao chép');
            copy.type = 'button';
            copy.addEventListener('click', async () => {
                try { await navigator.clipboard.writeText(data.owner.session_id); copy.textContent = 'Đã sao chép'; }
                catch { copy.textContent = 'Không thể sao chép; hãy chọn session ở trên'; }
            });
            session.append(copy);
        }
        header.append(session, node('p', '', `#${data.id} · Tạo ${time(data.created_at)} · ${data.turn_count} lượt · ${data.message_count} tin nhắn`));
        if (!data.messages.length) body.append(node('p', 'admin-chat-state', 'Hội thoại chưa có tin nhắn.'));
        for (const message of data.messages) {
            const article = node('article', `admin-chat-message${message.role === 'user' ? ' is-user' : ''}`);
            article.append(node('div', 'admin-chat-message-meta', `${message.role === 'user' ? 'Khách hàng' : 'Chatbot'} · ${time(message.created_at)}`), node('div', 'admin-chat-bubble', message.content));
            if (Array.isArray(message.products) && message.products.length) {
                const products = node('div', 'admin-chat-products');
                for (const product of message.products) {
                    if (!product || typeof product !== 'object') continue;
                    products.append(node('span', 'admin-chat-product', `${product.name || 'Sản phẩm'} · ${money(product.final_price ?? product.discount_price ?? product.price)}`));
                }
                article.append(products);
            }
            if (message.comparison != null) article.append(renderComparison(message.comparison));
            if (message.ai_log) article.append(renderAI(message.ai_log));
            body.append(article);
        }
        if (data.unmatched_logs.length) {
            const unmatched = node('section', 'admin-chat-unmatched');
            unmatched.append(node('h4', '', 'Log AI chưa ghép với tin nhắn'), node('p', 'admin-chat-message-meta', 'Không đủ dữ liệu để xác định câu trả lời tương ứng.'));
            for (const log of data.unmatched_logs) {
                const entry = node('div');
                entry.append(node('p', 'admin-chat-message-meta', `#${log.id} · ${time(log.created_at)} · ${log.user_message}`), renderAI(log));
                unmatched.append(entry);
            }
            body.append(unmatched);
        }
        body.scrollTop = body.scrollHeight;
    }
    async function selectConversation(id, push = false) {
        if (state.expired) return;
        detailController?.abort();
        const version = ++state.detailVersion;
        state.selected = id;
        markSelected();
        app.classList.add('is-thread-open');
        updateUrl(push);
        header.replaceChildren();
        body.replaceChildren();
        threadState.textContent = 'Đang tải tin nhắn…';
        detailRetry.hidden = true;
        thread.setAttribute('aria-busy', 'true');
        detailController = new AbortController();
        try {
            const data = await request(detailUrl(id), detailController.signal);
            if (version === state.detailVersion) renderDetail(data);
        } catch (error) {
            if (version !== state.detailVersion || error.name === 'AbortError') return;
            threadState.textContent = error.message;
            detailRetry.hidden = state.expired;
        } finally {
            if (version === state.detailVersion) thread.setAttribute('aria-busy', 'false');
        }
    }
    search.addEventListener('input', () => {
        // Invalidate immediately, before the debounce, so stale responses cannot win.
        state.listVersion++;
        listController?.abort();
        state.pendingReset = true;
        state.loading = false;
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(resetList, 300);
    });
    for (const button of filters) button.addEventListener('click', () => {
        state.status = button.dataset.status;
        resetList();
    });
    byId('chatbot-refresh').addEventListener('click', resetList);
    listRetry.addEventListener('click', loadList);
    more.addEventListener('click', loadList);
    detailRetry.addEventListener('click', () => selectConversation(state.selected));
    byId('chatbot-back').addEventListener('click', () => app.classList.remove('is-thread-open'));
    window.addEventListener('popstate', () => {
        const params = new URL(location.href).searchParams;
        state.q = params.get('q') || '';
        state.status = ['all', 'guest', 'registered', 'blocked'].includes(params.get('status')) ? params.get('status') : 'all';
        const id = Number(params.get('conv'));
        state.selected = Number.isSafeInteger(id) && id > 0 ? id : null;
        syncFilters();
        resetList();
        if (state.selected) selectConversation(state.selected);
        else {
            detailController?.abort();
            state.detailVersion++;
            thread.setAttribute('aria-busy', 'false');
            renderDetail(null);
            app.classList.remove('is-thread-open');
        }
    });
    syncFilters();
    appendItems(initial.listing);
    renderDetail(initial.detail);
    if (initial.detail && new URL(location.href).searchParams.has('conv')) app.classList.add('is-thread-open');
    if ('IntersectionObserver' in window) {
        observer = new IntersectionObserver(entries => {
            if (entries.some(entry => entry.isIntersecting)) checkSentinel();
        }, { root: list, rootMargin: '120px' });
        observer.observe(byId('chatbot-scroll-sentinel'));
        requestAnimationFrame(checkSentinel);
    }
})();
