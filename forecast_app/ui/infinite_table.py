"""Reusable server-side infinite-scroll table component for large Forecastr DataFrames."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import streamlit as st

_SMALL_TABLE_THRESHOLD = 1_000
_DOM_WINDOW_LIMIT = 3_000
_DATA_DOM_LIMIT = _DOM_WINDOW_LIMIT - 2

_COMPONENT_CSS = """
.it-shell {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    box-shadow: 0 1px 4px rgba(15, 42, 74, 0.05);
    overflow: hidden;
}
.it-scroll {
    overflow: auto;
    position: relative;
    background: #ffffff;
}
.it-table {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    font-size: 13px;
    color: #1e293b;
}
.it-table thead th {
    position: sticky;
    top: 0;
    z-index: 3;
    background: #0f2a4a;
    color: #ffffff;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    padding: 10px 12px;
    white-space: nowrap;
    border-bottom: 1px solid #1e3a5f;
    text-align: left;
}
.it-table thead th.num {
    text-align: right;
}
.it-table tbody tr {
    background: #ffffff;
    transition: background-color 120ms cubic-bezier(0.22, 1, 0.36, 1);
}
.it-table tbody tr:hover {
    background: #f1f5f9;
}
.it-table tbody tr.row-best {
    background: #ecfdf5;
    color: #065f46;
    font-weight: 600;
}
.it-table tbody tr.row-override {
    background: #eff6ff;
    color: #1e3a8a;
    font-weight: 600;
}
.it-table tbody tr.row-ineligible {
    color: #94a3b8;
}
.it-table tbody td {
    padding: 9px 12px;
    white-space: nowrap;
    border-bottom: 1px solid #e2e8f0;
    font-variant-numeric: tabular-nums;
}
.it-table tbody td.num {
    text-align: right;
}
.it-table tbody td.na {
    text-align: center;
    color: #cbd5e1;
}
.it-table tbody tr.it-spacer-top,
.it-table tbody tr.it-spacer-bottom {
    background: transparent !important;
    transition: none !important;
    pointer-events: none;
}
.it-table tbody tr.it-spacer-top td,
.it-table tbody tr.it-spacer-bottom td {
    padding: 0 !important;
    border: 0 !important;
    margin: 0 !important;
    font-size: 0 !important;
    line-height: 0 !important;
    background: transparent !important;
}
.it-table th.sticky-0,
.it-table td.sticky-0 {
    position: sticky;
    left: 0;
    z-index: 2;
    background: inherit;
    box-sizing: border-box;
    width: 120px;
    min-width: 120px;
    max-width: 120px;
    overflow: hidden;
    text-overflow: ellipsis;
}
.it-table thead th.sticky-0 {
    z-index: 5;
    background: #0f2a4a;
}
.it-table th.sticky-1,
.it-table td.sticky-1 {
    position: sticky;
    left: 120px;
    z-index: 2;
    background: inherit;
    box-sizing: border-box;
    box-shadow: 2px 0 4px -2px rgba(15, 42, 74, 0.12);
}
.it-table thead th.sticky-1 {
    z-index: 5;
    background: #0f2a4a;
}
.it-table td.cell-sel-fc {
    background: #ecfdf5;
    font-weight: 700;
}
.it-table td.cell-manual {
    background: #fffbeb;
    color: #b45309;
    font-weight: 600;
}
.it-pill {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    line-height: 1.4;
}
.it-pill-ok { background: #ecfdf5; color: #047857; }
.it-pill-warn { background: #fffbeb; color: #b45309; }
.it-pill-err { background: #fef2f2; color: #b91c1c; }
.it-pill-info { background: #eff6ff; color: #1d4ed8; }
.it-footer {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 10px 14px;
    font-size: 12px;
    color: #64748b;
    background: #f8fafc;
    border-top: 1px solid #e2e8f0;
}
.it-spinner {
    width: 14px;
    height: 14px;
    border: 2px solid #cbd5e1;
    border-top-color: #14b8a6;
    border-radius: 50%;
    animation: itSpin 0.8s linear infinite;
}
.it-retry {
    background: none;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 2px 10px;
    font-size: 12px;
    color: #0f2a4a;
    cursor: pointer;
}
@keyframes itSpin {
    to { transform: rotate(360deg); }
}
@media (prefers-reduced-motion: reduce) {
    .it-spinner { animation: none !important; }
    .it-table tbody tr { transition: none !important; }
}
"""

_COMPONENT_JS = """
export default function(component) {
    const { data, setTriggerValue, parentElement } = component;
    if (!data || !parentElement) return;

    let shell = parentElement.querySelector('.it-shell');
    let state = parentElement.__itState;

    if (!shell || !state) {
        parentElement.innerHTML = '';
        shell = document.createElement('div');
        shell.className = 'it-shell';

        const scroller = document.createElement('div');
        scroller.className = 'it-scroll';

        const table = document.createElement('table');
        table.className = 'it-table';
        const thead = document.createElement('thead');
        const tbody = document.createElement('tbody');
        table.appendChild(thead);
        table.appendChild(tbody);

        const footer = document.createElement('div');
        footer.className = 'it-footer';

        const sentinel = document.createElement('div');
        sentinel.className = 'it-sentinel';
        sentinel.style.height = '2px';
        sentinel.style.width = '100%';

        scroller.appendChild(table);
        scroller.appendChild(sentinel);
        scroller.appendChild(footer);
        shell.appendChild(scroller);
        parentElement.appendChild(shell);

        state = {
            version: null,
            windowStart: 0,
            windowEnd: 0,
            loadedOffset: 0,
            topSpacerPx: 0,
            bottomSpacerPx: 0,
            avgRowHeight: 37,
            seq: 0,
            loading: false,
            lastTimer: null,
            scrollTimer: null,
            observer: null,
            scrollHandler: null,
            scroller,
            table,
            thead,
            tbody,
            footer,
            sentinel,
            topSpacerTr: null,
            bottomSpacerTr: null,
            columns: [],
        };
        parentElement.__itState = state;
    }

    const { scroller, table, thead, tbody, footer, sentinel } = state;
    scroller.style.maxHeight = (data.height || 520) + 'px';
    scroller.style.height = (data.height || 520) + 'px';

    function dataDomLimit() {
        if (data.data_dom_limit) return data.data_dom_limit;
        return Math.max(1, (data.dom_limit || 3000) - 2);
    }

    function getDataRowCount() {
        return tbody.children.length - (state.topSpacerTr ? 1 : 0) - (state.bottomSpacerTr ? 1 : 0);
    }

    function getFirstDataRow() {
        let el = state.topSpacerTr ? state.topSpacerTr.nextElementSibling : tbody.firstElementChild;
        return el === state.bottomSpacerTr ? null : el;
    }

    function getLastDataRow() {
        let el = state.bottomSpacerTr ? state.bottomSpacerTr.previousElementSibling : tbody.lastElementChild;
        return el === state.topSpacerTr ? null : el;
    }

    function makeSpacerRow(cls, px, colCount) {
        const tr = document.createElement('tr');
        tr.className = cls;
        tr.setAttribute('aria-hidden', 'true');
        const td = document.createElement('td');
        td.colSpan = Math.max(1, colCount);
        td.style.height = Math.round(px) + 'px';
        tr.appendChild(td);
        return tr;
    }

    function syncTopSpacer() {
        const px = Math.max(0, Math.round(state.topSpacerPx));
        state.topSpacerPx = px;
        if (px <= 0) {
            if (state.topSpacerTr && state.topSpacerTr.parentNode === tbody) {
                tbody.removeChild(state.topSpacerTr);
            }
            state.topSpacerTr = null;
            return;
        }
        const colCount = Math.max(1, state.columns.length);
        if (!state.topSpacerTr || state.topSpacerTr.parentNode !== tbody) {
            state.topSpacerTr = makeSpacerRow('it-spacer-top', px, colCount);
            tbody.insertBefore(state.topSpacerTr, tbody.firstChild);
        } else {
            const td = state.topSpacerTr.firstElementChild;
            if (td) {
                td.colSpan = colCount;
                td.style.height = px + 'px';
            }
        }
    }

    function syncBottomSpacer() {
        const px = Math.max(0, Math.round(state.bottomSpacerPx));
        state.bottomSpacerPx = px;
        if (px <= 0) {
            if (state.bottomSpacerTr && state.bottomSpacerTr.parentNode === tbody) {
                tbody.removeChild(state.bottomSpacerTr);
            }
            state.bottomSpacerTr = null;
            return;
        }
        const colCount = Math.max(1, state.columns.length);
        if (!state.bottomSpacerTr || state.bottomSpacerTr.parentNode !== tbody) {
            state.bottomSpacerTr = makeSpacerRow('it-spacer-bottom', px, colCount);
            tbody.appendChild(state.bottomSpacerTr);
        } else {
            const td = state.bottomSpacerTr.firstElementChild;
            if (td) {
                td.colSpan = colCount;
                td.style.height = px + 'px';
            }
        }
    }

    function updateAvgRowHeightFromRows(rowEls) {
        if (!rowEls || rowEls.length === 0) return;
        const limit = Math.min(rowEls.length, 40);
        let sum = 0;
        let count = 0;
        for (let i = 0; i < limit; i++) {
            const h = rowEls[i].offsetHeight;
            if (h > 0) {
                sum += h;
                count += 1;
            }
        }
        if (count > 0) {
            const sampleAvg = sum / count;
            state.avgRowHeight = state.avgRowHeight ? (state.avgRowHeight * 0.4 + sampleAvg * 0.6) : sampleAvg;
        }
    }

    function makeCellContent(colSpec, cellVal, rowMeta) {
        const td = document.createElement('td');
        if (colSpec.stickyIdx === 0) td.classList.add('sticky-0');
        if (colSpec.stickyIdx === 1) td.classList.add('sticky-1');
        if (cellVal === '—' || cellVal === null || cellVal === undefined || cellVal === '') {
            td.classList.add('na');
            td.textContent = '—';
            return td;
        }
        if (colSpec.isNum) td.classList.add('num');
        if (colSpec.role === 'selected_forecast') td.classList.add('cell-sel-fc');
        if (colSpec.role === 'manual_adj') td.classList.add('cell-manual');

        if (colSpec.role === 'pill_elig') {
            const span = document.createElement('span');
            const s = String(cellVal);
            span.className = 'it-pill ' + (s.startsWith('Eligible') ? 'it-pill-ok' : (s.includes('Review') ? 'it-pill-warn' : 'it-pill-err'));
            span.textContent = s;
            td.appendChild(span);
            return td;
        }
        if (colSpec.role === 'pill_model') {
            const span = document.createElement('span');
            const s = String(cellVal);
            if (rowMeta && rowMeta.modelDiffers && colSpec.name === 'Selected Model') {
                span.className = 'it-pill it-pill-warn';
            } else if (s === 'No Eligible Best Fit') {
                span.className = 'it-pill it-pill-err';
            } else {
                span.className = 'it-pill it-pill-info';
            }
            span.textContent = s;
            td.appendChild(span);
            return td;
        }
        const text = String(cellVal);
        if (colSpec.stickyIdx === 0) td.title = text;
        td.textContent = text;
        return td;
    }

    function buildRowNodes(rows, columns) {
        const frag = document.createDocumentFragment();
        const created = [];
        for (let i = 0; i < rows.length; i++) {
            const rec = rows[i];
            const tr = document.createElement('tr');
            if (rec.__rowClass) tr.className = rec.__rowClass;
            const meta = rec.__meta || null;
            for (let c = 0; c < columns.length; c++) {
                const colSpec = columns[c];
                tr.appendChild(makeCellContent(colSpec, rec.cells[c], meta));
            }
            frag.appendChild(tr);
            created.push(tr);
        }
        return { frag, created };
    }

    function renderHeaders(columns) {
        thead.innerHTML = '';
        const htr = document.createElement('tr');
        for (const colSpec of columns) {
            const th = document.createElement('th');
            if (colSpec.isNum) th.classList.add('num');
            if (colSpec.stickyIdx === 0) th.classList.add('sticky-0');
            if (colSpec.stickyIdx === 1) th.classList.add('sticky-1');
            th.textContent = colSpec.label;
            htr.appendChild(th);
        }
        thead.appendChild(htr);
    }

    function renderFreshWindow(rows, columns, startOffset, endOffset, loadedOffset, preserveScroll) {
        const prevScroll = preserveScroll ? scroller.scrollTop : 0;
        tbody.innerHTML = '';
        state.topSpacerTr = null;
        state.bottomSpacerTr = null;

        const { frag, created } = buildRowNodes(rows, columns);
        tbody.appendChild(frag);
        updateAvgRowHeightFromRows(created);

        state.windowStart = startOffset;
        state.windowEnd = endOffset;
        state.loadedOffset = Math.max(loadedOffset, endOffset);

        const avgH = state.avgRowHeight || 37;
        state.topSpacerPx = startOffset > 0 ? Math.round(startOffset * avgH) : 0;
        state.bottomSpacerPx = state.loadedOffset > endOffset ? Math.round((state.loadedOffset - endOffset) * avgH) : 0;
        syncTopSpacer();
        syncBottomSpacer();

        if (preserveScroll) {
            scroller.scrollTop = prevScroll;
        } else if (startOffset > 0) {
            scroller.scrollTop = state.topSpacerPx;
        } else {
            scroller.scrollTop = 0;
        }
    }

    function appendBatch(rows, columns, newEndOffset, newLoadedOffset) {
        const { frag, created } = buildRowNodes(rows, columns);
        tbody.insertBefore(frag, state.bottomSpacerTr || null);

        // Read heights in one layout pass before any removals
        let appendedPx = 0;
        for (let i = 0; i < created.length; i++) {
            appendedPx += created[i].offsetHeight || state.avgRowHeight || 37;
        }
        if (created.length > 0) {
            const batchAvg = appendedPx / created.length;
            state.avgRowHeight = state.avgRowHeight ? (state.avgRowHeight * 0.4 + batchAvg * 0.6) : batchAvg;
        }

        const limit = dataDomLimit();
        const excess = Math.max(0, getDataRowCount() - limit);
        const toEvict = [];
        let evictedPx = 0;
        if (excess > 0) {
            let cur = getFirstDataRow();
            for (let i = 0; i < excess && cur; i++) {
                toEvict.push(cur);
                evictedPx += cur.offsetHeight || state.avgRowHeight || 37;
                cur = cur.nextElementSibling;
                if (cur === state.bottomSpacerTr) cur = null;
            }
        }

        // Write mutations together: scroller.scrollTop stays invariant because topSpacerPx replaces evictedPx
        for (let i = 0; i < toEvict.length; i++) {
            tbody.removeChild(toEvict[i]);
        }
        if (excess > 0) {
            state.topSpacerPx += evictedPx;
            state.windowStart += excess;
            syncTopSpacer();
        }

        state.windowEnd = newEndOffset;
        state.loadedOffset = Math.max(state.loadedOffset, newLoadedOffset, newEndOffset);
        if (state.bottomSpacerPx > 0) {
            if (state.windowEnd >= state.loadedOffset) {
                state.bottomSpacerPx = 0;
            } else {
                state.bottomSpacerPx = Math.max(0, state.bottomSpacerPx - appendedPx);
            }
            syncBottomSpacer();
        }
    }

    function prependBatch(rows, columns, newStartOffset, newEndOffset, newLoadedOffset) {
        const prevScrollTop = scroller.scrollTop;
        const oldTopSpacerPx = state.topSpacerPx;
        const { frag, created } = buildRowNodes(rows, columns);
        const ref = state.topSpacerTr ? state.topSpacerTr.nextElementSibling : tbody.firstElementChild;
        tbody.insertBefore(frag, ref || null);

        // Single layout read pass for prepended rows and excess bottom rows
        let prependedRowsHeight = 0;
        for (let i = 0; i < created.length; i++) {
            prependedRowsHeight += created[i].offsetHeight || state.avgRowHeight || 37;
        }
        if (created.length > 0) {
            const batchAvg = prependedRowsHeight / created.length;
            state.avgRowHeight = state.avgRowHeight ? (state.avgRowHeight * 0.4 + batchAvg * 0.6) : batchAvg;
        }

        const limit = dataDomLimit();
        const excess = Math.max(0, getDataRowCount() - limit);
        const toTrim = [];
        let trimmedBottomPx = 0;
        if (excess > 0) {
            let cur = getLastDataRow();
            for (let i = 0; i < excess && cur; i++) {
                toTrim.push(cur);
                trimmedBottomPx += cur.offsetHeight || state.avgRowHeight || 37;
                cur = cur.previousElementSibling;
                if (cur === state.topSpacerTr) cur = null;
            }
        }

        // Write mutations together
        for (let i = 0; i < toTrim.length; i++) {
            tbody.removeChild(toTrim[i]);
        }

        const newTopSpacerPx = newStartOffset <= 0 ? 0 : Math.max(0, oldTopSpacerPx - prependedRowsHeight);
        const topSpacerReductionPx = oldTopSpacerPx - newTopSpacerPx;
        state.topSpacerPx = newTopSpacerPx;
        syncTopSpacer();

        if (excess > 0) {
            state.bottomSpacerPx += trimmedBottomPx;
            syncBottomSpacer();
        }

        state.windowStart = newStartOffset;
        state.windowEnd = newEndOffset;
        state.loadedOffset = Math.max(state.loadedOffset, newLoadedOffset, newEndOffset);

        const heightDelta = prependedRowsHeight - topSpacerReductionPx;
        if (heightDelta !== 0) {
            scroller.scrollTop = Math.max(0, prevScrollTop + heightDelta);
        }
    }

    function renderFooter() {
        footer.innerHTML = '';
        if (data.error) {
            const msg = document.createElement('span');
            msg.textContent = 'Failed to load more rows. ';
            const btn = document.createElement('button');
            btn.className = 'it-retry';
            btn.textContent = 'Retry';
            btn.onclick = () => triggerNeedMore(true);
            footer.appendChild(msg);
            footer.appendChild(btn);
            return;
        }
        if (state.loading) {
            const sp = document.createElement('span');
            sp.className = 'it-spinner';
            const txt = document.createElement('span');
            txt.textContent = 'Loading more...';
            footer.appendChild(sp);
            footer.appendChild(txt);
            return;
        }
        if (state.windowEnd >= data.target_cap) {
            const done = document.createElement('span');
            if (data.total_rows > data.max_rows) {
                done.textContent = 'Showing first ' + data.max_rows.toLocaleString() + ' of ' + data.total_rows.toLocaleString() + ' rows. Refine filters or download full dataset.';
            } else {
                done.textContent = 'End of data - ' + data.total_rows.toLocaleString() + ' rows';
            }
            footer.appendChild(done);
            sentinel.style.display = 'none';
        } else {
            sentinel.style.display = 'block';
            const hint = document.createElement('span');
            hint.textContent = 'Scroll to load more (' + state.windowEnd.toLocaleString() + ' / ' + data.target_cap.toLocaleString() + ')';
            footer.appendChild(hint);
        }
    }

    function dispatchAction(payloadObj, debounceMs, force) {
        if (!force && state.loading) return;
        if (state.lastTimer) clearTimeout(state.lastTimer);
        state.lastTimer = setTimeout(() => {
            if (!force && state.loading) return;
            state.loading = true;
            renderFooter();
            state.seq = (state.seq || 0) + 1;
            const fullPayload = Object.assign({}, payloadObj, {
                seq: state.seq,
                version: data.version_token,
            });
            setTriggerValue('action', JSON.stringify(fullPayload));
        }, debounceMs);
    }

    function triggerNeedMore(force) {
        if (!force && (state.loading || state.windowEnd >= data.target_cap)) return;
        if (state.windowEnd >= data.target_cap) return;
        dispatchAction({
            action: 'need_more',
            start: state.windowStart,
            end: state.windowEnd,
            loaded: state.windowEnd,
        }, force ? 10 : 80, force);
    }

    function triggerNeedPrev() {
        if (state.loading || state.windowStart <= 0) return;
        dispatchAction({
            action: 'need_prev',
            start: state.windowStart,
            end: state.windowEnd,
        }, 80, false);
    }

    function triggerSeekWindow(targetRow) {
        if (state.loading) return;
        dispatchAction({
            action: 'seek_window',
            target_row: targetRow,
        }, 60, false);
    }

    function checkScrollPosition() {
        if (state.loading) return;
        const st = scroller.scrollTop;
        const ch = scroller.clientHeight;

        // 1. Fast jump into topSpacerPx
        if (state.windowStart > 0 && state.topSpacerPx > 0 && st < state.topSpacerPx - 100) {
            const avgH = state.avgRowHeight || 37;
            const targetRow = Math.max(0, Math.min(data.target_cap - 1, Math.floor(st / avgH)));
            triggerSeekWindow(targetRow);
            return;
        }

        // 2. Fast jump into bottomSpacerPx
        let bottomSpacerStart = Infinity;
        if (state.bottomSpacerPx > 0 && state.bottomSpacerTr && state.bottomSpacerTr.parentNode === tbody) {
            bottomSpacerStart = table.offsetTop + state.bottomSpacerTr.offsetTop;
        }
        if (state.bottomSpacerPx > 0 && st + ch > bottomSpacerStart + 100) {
            const avgH = state.avgRowHeight || 37;
            const targetRow = Math.max(0, Math.min(data.target_cap - 1, Math.floor(st / avgH)));
            triggerSeekWindow(targetRow);
            return;
        }

        // 3. Smooth scroll near top edge of rendered window
        if (state.windowStart > 0 && st <= state.topSpacerPx + 250) {
            triggerNeedPrev();
            return;
        }

        // 4. Smooth scroll near bottom edge of rendered window
        if (state.windowEnd < data.target_cap) {
            const triggerEdge = state.bottomSpacerPx > 0 ? bottomSpacerStart : scroller.scrollHeight;
            if (st + ch >= triggerEdge - 250) {
                triggerNeedMore(false);
            }
        }
    }

    const versionChanged = state.version !== data.version_token;
    const mode = data.mode || (data.append ? 'append' : 'replace');
    const targetStart = data.start_offset || 0;
    const targetEnd = data.end_offset || 0;
    const targetLoaded = data.rows_loaded || targetEnd;

    if (versionChanged) {
        state.version = data.version_token;
        state.seq = 0;
        state.columns = data.columns || [];
        renderHeaders(state.columns);
        renderFreshWindow(data.rows || [], state.columns, targetStart, targetEnd, targetLoaded, !data.reset_scroll && targetStart > 0);
    } else if (mode === 'append') {
        const bStart = data.batch_start !== undefined ? data.batch_start : targetStart;
        const bEnd = data.batch_end !== undefined ? data.batch_end : targetEnd;
        if (bStart === state.windowEnd && bEnd > state.windowEnd) {
            appendBatch(data.rows || [], state.columns, bEnd, targetLoaded);
        } else if (state.windowStart !== targetStart || state.windowEnd !== targetEnd) {
            state.columns = data.columns || state.columns;
            renderFreshWindow(data.rows || [], state.columns, targetStart, targetEnd, targetLoaded, true);
        }
    } else if (mode === 'prepend') {
        const bStart = data.batch_start !== undefined ? data.batch_start : targetStart;
        const bEnd = data.batch_end !== undefined ? data.batch_end : targetEnd;
        if (bEnd === state.windowStart && bStart < state.windowStart) {
            prependBatch(data.rows || [], state.columns, targetStart, targetEnd, targetLoaded);
        } else if (state.windowStart !== targetStart || state.windowEnd !== targetEnd) {
            state.columns = data.columns || state.columns;
            renderFreshWindow(data.rows || [], state.columns, targetStart, targetEnd, targetLoaded, true);
        }
    } else if (mode === 'seek') {
        state.columns = data.columns || state.columns;
        renderFreshWindow(data.rows || [], state.columns, targetStart, targetEnd, targetLoaded, true);
    } else if (mode === 'replace') {
        state.columns = data.columns || state.columns;
        renderHeaders(state.columns);
        renderFreshWindow(data.rows || [], state.columns, targetStart, targetEnd, targetLoaded, !data.reset_scroll);
    } else {
        // mode === 'sync': preserve DOM & scrollTop if window already matches
        if (state.windowStart !== targetStart || state.windowEnd !== targetEnd) {
            state.columns = data.columns || state.columns;
            renderFreshWindow(data.rows || [], state.columns, targetStart, targetEnd, targetLoaded, true);
        } else {
            state.loadedOffset = Math.max(state.loadedOffset, targetLoaded);
        }
    }

    state.loading = false;
    renderFooter();

    if (state.scrollHandler) {
        scroller.removeEventListener('scroll', state.scrollHandler);
    }
    state.scrollHandler = () => {
        if (state.scrollTimer) clearTimeout(state.scrollTimer);
        state.scrollTimer = setTimeout(checkScrollPosition, 60);
    };
    scroller.addEventListener('scroll', state.scrollHandler, { passive: true });

    if (state.observer) {
        state.observer.disconnect();
    }
    state.observer = new IntersectionObserver((entries) => {
        for (const entry of entries) {
            if (entry.isIntersecting) {
                triggerNeedMore(false);
                break;
            }
        }
    }, { root: scroller, rootMargin: '200px 0px', threshold: 0.01 });
    state.observer.observe(sentinel);

    return () => {
        if (state.lastTimer) clearTimeout(state.lastTimer);
        if (state.scrollTimer) clearTimeout(state.scrollTimer);
        if (state.scrollHandler) scroller.removeEventListener('scroll', state.scrollHandler);
        if (state.observer) state.observer.disconnect();
    };
}
"""

_INFINITE_COMPONENT = None
try:
    if hasattr(st, "components") and hasattr(st.components, "v2"):
        _INFINITE_COMPONENT = st.components.v2.component(
            "forecastr.infinite_table",
            css=_COMPONENT_CSS,
            js=_COMPONENT_JS,
            isolate_styles=True,
        )
except Exception:
    _INFINITE_COMPONENT = None


def compute_df_version(df: pd.DataFrame) -> str:
    """Compute a fast O(1) version token without scanning the entire DataFrame."""
    if df is None:
        return hashlib.sha1(b"none").hexdigest()[:12]
    cols = tuple((repr(c), str(t)) for c, t in zip(df.columns, df.dtypes))
    idx = df.index
    n = len(df)
    if df.empty or n == 0:
        idx_meta = (n, str(idx.dtype))
        sig = f"empty:{df.shape}|{cols}|{idx_meta}"
        return hashlib.sha1(sig.encode("utf-8", errors="ignore")).hexdigest()[:12]

    idx_meta = (n, str(idx.dtype), repr(idx[0]), repr(idx[n // 2]), repr(idx[-1]))
    sample_idx = np.unique(
        np.append(np.linspace(0, n - 1, num=min(16, n), dtype=int), n // 2)
    )
    sample_rows = tuple(
        tuple(repr(v) for v in row)
        for row in df.iloc[sample_idx].itertuples(index=False, name=None)
    )
    sig = f"{df.shape}|{cols}|{idx_meta}|{sample_rows}"
    return hashlib.sha1(sig.encode("utf-8", errors="ignore")).hexdigest()[:12]


@st.cache_data(show_spinner=False)
def compute_row_order(
    _df: pd.DataFrame,
    data_version: str,
    sort_col: Optional[Any],
    sort_asc: bool,
    search_query: str,
) -> np.ndarray:
    """
    Server-side vectorized search and sort returning ONLY positional integer indices.
    Never copies `_df` and caches only compact integer arrays keyed by small tokens.
    """
    n = len(_df)
    if n == 0:
        return np.empty(0, dtype=np.int64)

    query = (search_query or "").strip()
    if query:
        q_lower = query.lower()
        mask = np.zeros(n, dtype=bool)
        for col in _df.columns:
            s = _df[col]
            if isinstance(s, pd.DataFrame):
                s = s.iloc[:, 0]
            if isinstance(s.dtype, pd.CategoricalDtype):
                cats = s.cat.categories.astype(str).str.lower()
                cat_match = np.asarray(cats.str.contains(q_lower, regex=False, na=False), dtype=bool)
                matched_codes = np.flatnonzero(cat_match)
                if len(matched_codes) > 0:
                    mask |= np.isin(s.cat.codes.to_numpy(), matched_codes)
            elif pd.api.types.is_bool_dtype(s):
                mask |= s.astype("string").str.lower().str.contains(q_lower, na=False, regex=False).to_numpy(dtype=bool, na_value=False)
            elif pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s):
                # Fast match when numeric query or date substring
                if any(ch.isdigit() or ch in ".-" for ch in q_lower):
                    mask |= s.astype(str).str.lower().str.contains(q_lower, na=False, regex=False).to_numpy(dtype=bool, na_value=False)
            else:
                mask |= s.astype("string").str.lower().str.contains(q_lower, na=False, regex=False).to_numpy(dtype=bool, na_value=False)
        idx = np.flatnonzero(mask)
    else:
        idx = np.arange(n, dtype=np.int64)

    if len(idx) == 0:
        return idx

    if sort_col is not None and sort_col in _df.columns:
        sub_series = _df[sort_col].iloc[idx]
        if isinstance(sub_series, pd.DataFrame):
            sub_series = sub_series.iloc[:, 0]
        try:
            ordered = (
                sub_series.reset_index(drop=True)
                .sort_values(ascending=sort_asc, kind="mergesort", na_position="last")
                .index.to_numpy(dtype=np.int64)
            )
        except TypeError:
            ordered = (
                sub_series.astype("string")
                .reset_index(drop=True)
                .sort_values(ascending=sort_asc, kind="mergesort", na_position="last")
                .index.to_numpy(dtype=np.int64)
            )
        idx = idx[ordered]

    return idx.astype(np.int64, copy=False)


def slice_table_window(
    df: pd.DataFrame,
    order_idx: Optional[np.ndarray],
    start: int,
    end: int,
    max_rows: int = 50_000,
) -> pd.DataFrame:
    """Slice window `[start:end]` capped at `max_rows` without copying `df`."""
    total_avail = len(order_idx) if order_idx is not None else len(df)
    capped = min(total_avail, max_rows)
    s = max(0, min(int(start), capped))
    e = max(s, min(int(end), capped))
    if order_idx is not None:
        return df.iloc[order_idx[s:e]]
    return df.iloc[s:e]


def _format_scalar(val: Any, col_name: str, is_pct: bool, is_int: bool) -> Any:
    if val is None:
        return "—"
    if isinstance(val, pd.Timestamp):
        return "—" if pd.isna(val) else val.strftime("%Y-%m-%d")
    if isinstance(val, (float, np.floating)):
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return "—"
        if is_pct:
            return f"{f:+.2f}%" if "Bias" in col_name else f"{f:.2f}%"
        return f"{f:,.0f}" if is_int else f"{f:,.2f}"
    if isinstance(val, (int, np.integer)) and not isinstance(val, bool):
        return f"{int(val):,}"
    try:
        if pd.isna(val):
            return "—"
    except Exception:
        pass
    s = str(val)
    return "—" if s in ("", "nan", "NaN", "None", "<NA>", "NaT") else s


def format_window_records(
    window_df: pd.DataFrame,
    column_config: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Serialize ONLY the loaded window slice for the bidirectional frontend."""
    raw_cols = list(window_df.columns)
    cols = [str(c) for c in raw_cols]
    is_workbench = "Eligibility Status" in cols and "Best Model" in cols
    is_comparison = "Selection Status" in cols and "Model Rank" in cols

    col_specs: List[Dict[str, Any]] = []
    pct_cols = {"WAPE", "MAPE", "Forecast Bias", "Avg WAPE (%)", "Avg MAPE (%)", "Avg Forecast Bias (%)"}
    int_cols = {"Model Rank", "Rank", "Source Row", "Transaction Count"}

    for i, (raw_c, c) in enumerate(zip(raw_cols, cols)):
        s = window_df.iloc[:, i]
        is_num = bool((not pd.api.types.is_bool_dtype(s)) and pd.api.types.is_numeric_dtype(s))
        role = "text"
        if is_workbench:
            if c == "Eligibility Status":
                role = "pill_elig"
            elif c in ("Selected Model", "Best Model"):
                role = "pill_model"
            elif c == "Selected Forecast":
                role = "selected_forecast"
            elif c == "Manually Adjusted Forecast":
                role = "manual_adj"
        sticky_idx = -1
        if (is_workbench or len(cols) >= 12) and c in ("Product ID", "Location ID"):
            sticky_idx = 0 if c == "Product ID" else (1 if "Product ID" in cols else 0)
        cfg = None
        if column_config:
            if raw_c in column_config and isinstance(column_config[raw_c], dict):
                cfg = column_config[raw_c]
            elif c in column_config and isinstance(column_config[c], dict):
                cfg = column_config[c]
        label = str(cfg.get("label", c)) if cfg else c
        col_specs.append(
            {
                "name": c,
                "label": label,
                "isNum": is_num,
                "isPct": c in pct_cols,
                "isInt": c in int_cols or pd.api.types.is_integer_dtype(s),
                "role": role,
                "stickyIdx": sticky_idx,
            }
        )

    sel_idx = cols.index("Selected Model") if is_workbench and "Selected Model" in cols else -1
    best_idx = cols.index("Best Model") if is_workbench and "Best Model" in cols else -1
    status_idx = cols.index("Selection Status") if is_comparison and "Selection Status" in cols else -1

    records: List[Dict[str, Any]] = []
    for row_vals in window_df.itertuples(index=False, name=None):
        cells = [
            _format_scalar(val, spec["name"], spec["isPct"], spec["isInt"])
            for val, spec in zip(row_vals, col_specs)
        ]
        row_cls = ""
        meta: Optional[Dict[str, Any]] = None
        if is_comparison and status_idx >= 0:
            st_str = str(row_vals[status_idx] or "")
            if st_str == "Best Fit (Auto-Selected)":
                row_cls = "row-best"
            elif st_str == "Manual Override (Selected)":
                row_cls = "row-override"
            elif st_str.startswith("Ineligible"):
                row_cls = "row-ineligible"
        if is_workbench and sel_idx >= 0 and best_idx >= 0:
            meta = {"modelDiffers": str(row_vals[sel_idx]) != str(row_vals[best_idx])}
        records.append({"cells": cells, "__rowClass": row_cls, "__meta": meta})

    clean_specs = [
        {k: v for k, v in sp.items() if k in ("name", "label", "isNum", "role", "stickyIdx")}
        for sp in col_specs
    ]
    return clean_specs, records


def _render_export_button(
    df: pd.DataFrame,
    key: str,
    export_df_fn: Optional[Callable[[], Any]],
) -> None:
    if export_df_fn is None:
        return

    def _lazy_bytes() -> bytes:
        out = export_df_fn()
        if isinstance(out, (bytes, bytearray)):
            return bytes(out)
        if isinstance(out, str):
            return out.encode("utf-8")
        if isinstance(out, pd.DataFrame):
            return out.to_csv(index=False).encode("utf-8")
        return b""

    st.download_button(
        label="Download full data (CSV)",
        data=_lazy_bytes,
        file_name=f"{key}_full.csv",
        mime="text/csv",
        key=f"{key}__export_btn",
    )


@st.fragment
def _render_infinite_fragment(
    df: pd.DataFrame,
    key: str,
    data_ver: str,
    page_size: int,
    max_rows: int,
    height: int,
    column_config: Optional[Dict[str, Any]],
    sortable: bool,
    searchable: bool,
    export_df_fn: Optional[Callable[[], Any]],
) -> None:
    page_size = max(1, int(page_size))
    raw_cols = list(df.columns)
    cols = [str(c) for c in raw_cols]
    raw_col_by_label: Dict[str, Any] = {str(raw_c): raw_c for raw_c in raw_cols}
    ctrl_cols = []
    if searchable:
        ctrl_cols.append(2.2)
    if sortable:
        ctrl_cols.extend([1.6, 1.0])

    if ctrl_cols:
        ui_cols = st.columns(ctrl_cols)
        idx_ptr = 0
        if searchable:
            with ui_cols[idx_ptr]:
                search_q = st.text_input(
                    "Search",
                    value=st.session_state.get(f"{key}__search", ""),
                    placeholder="Filter rows across columns...",
                    label_visibility="collapsed",
                    key=f"{key}__search_input",
                )
            idx_ptr += 1
        else:
            search_q = ""

        if sortable:
            sort_opts = ["(Default order)"] + cols
            curr_sort = st.session_state.get(f"{key}__sort")
            curr_col = curr_sort[0] if curr_sort and curr_sort[0] in cols else "(Default order)"
            curr_dir = "Ascending" if (not curr_sort or curr_sort[1]) else "Descending"
            with ui_cols[idx_ptr]:
                chosen_col = st.selectbox(
                    "Sort by",
                    options=sort_opts,
                    index=sort_opts.index(curr_col),
                    label_visibility="collapsed",
                    key=f"{key}__sort_col",
                )
            with ui_cols[idx_ptr + 1]:
                chosen_dir = st.selectbox(
                    "Direction",
                    options=["Ascending", "Descending"],
                    index=0 if curr_dir == "Ascending" else 1,
                    label_visibility="collapsed",
                    key=f"{key}__sort_dir",
                    disabled=(chosen_col == "(Default order)"),
                )
            sort_col = None if chosen_col == "(Default order)" else chosen_col
            sort_asc = chosen_dir == "Ascending"
        else:
            sort_col = None
            sort_asc = True
    else:
        search_q = ""
        sort_col = None
        sort_asc = True

    raw_sort_col = raw_col_by_label.get(sort_col) if sort_col is not None else None
    sort_state = (sort_col, sort_asc) if sort_col is not None else None
    view_sig = f"{data_ver}:{sort_state}:{search_q}"

    order_idx = (
        compute_row_order(df, data_ver, raw_sort_col, sort_asc, search_q)
        if (raw_sort_col is not None or bool(search_q.strip()))
        else None
    )
    total_matching = len(order_idx) if order_idx is not None else len(df)
    target_cap = min(total_matching, max_rows)
    initial_end = min(page_size, target_cap)

    reset_view = st.session_state.get(f"{key}__version") != view_sig
    if reset_view:
        st.session_state[f"{key}__version"] = view_sig
        st.session_state[f"{key}__sort"] = sort_state
        st.session_state[f"{key}__search"] = search_q
        st.session_state[f"{key}__window_start"] = 0
        st.session_state[f"{key}__window_end"] = initial_end
        st.session_state[f"{key}__rows_loaded"] = initial_end
        st.session_state[f"{key}__last_seq"] = 0
        st.session_state.pop(f"{key}__pending_action", None)

    if total_matching == 0:
        st.info("No rows match.")
        _render_export_button(df, key, export_df_fn)
        return

    loaded = int(st.session_state.get(f"{key}__rows_loaded", initial_end))
    loaded = max(initial_end, min(loaded, target_cap))
    window_end = int(st.session_state.get(f"{key}__window_end", loaded))
    window_end = max(initial_end, min(window_end, target_cap))
    window_start = int(st.session_state.get(f"{key}__window_start", max(0, window_end - _DATA_DOM_LIMIT)))
    window_start = max(0, min(window_start, window_end))
    if window_end - window_start > _DATA_DOM_LIMIT:
        window_start = window_end - _DATA_DOM_LIMIT
    loaded = max(loaded, window_end)
    st.session_state[f"{key}__window_start"] = window_start
    st.session_state[f"{key}__window_end"] = window_end
    st.session_state[f"{key}__rows_loaded"] = loaded

    comp_key = f"{key}_v2_grid"
    while "__" in comp_key:
        comp_key = comp_key.replace("__", "_")

    def _on_trigger() -> None:
        raw_val = st.session_state.get(comp_key)
        action_raw = raw_val.get("action") if isinstance(raw_val, dict) else getattr(raw_val, "action", None)
        if not action_raw:
            return
        try:
            msg = json.loads(action_raw) if isinstance(action_raw, str) else dict(action_raw)
        except Exception:
            return
        if msg.get("version") != view_sig:
            return
        seq = msg.get("seq")
        if seq is not None:
            try:
                seq_int = int(seq)
            except (TypeError, ValueError):
                return
            last_seq = int(st.session_state.get(f"{key}__last_seq", 0))
            if seq_int <= last_seq:
                return
            st.session_state[f"{key}__last_seq"] = seq_int

        act = msg.get("action")
        curr_start = int(st.session_state.get(f"{key}__window_start", window_start))
        curr_end = int(st.session_state.get(f"{key}__window_end", window_end))
        curr_loaded = int(st.session_state.get(f"{key}__rows_loaded", loaded))

        if act == "need_more":
            req_end = max(0, min(int(msg.get("end", msg.get("loaded", curr_end))), target_cap))
            if req_end >= target_cap:
                return
            next_end = min(target_cap, req_end + page_size)
            base_start = curr_start if req_end == curr_end else 0
            next_start = max(base_start, next_end - _DATA_DOM_LIMIT)
            next_loaded = max(curr_loaded, next_end)
            st.session_state[f"{key}__window_start"] = next_start
            st.session_state[f"{key}__window_end"] = next_end
            st.session_state[f"{key}__rows_loaded"] = next_loaded
            if req_end == curr_end and next_end > req_end:
                st.session_state[f"{key}__pending_action"] = {
                    "mode": "append",
                    "batch_start": req_end,
                    "batch_end": next_end,
                }
            else:
                st.session_state[f"{key}__pending_action"] = {"mode": "replace"}
        elif act == "need_prev":
            req_start = max(0, min(int(msg.get("start", curr_start)), target_cap))
            if req_start <= 0:
                return
            next_start = max(0, req_start - page_size)
            base_end = curr_end if req_start == curr_start else target_cap
            next_end = min(base_end, next_start + _DATA_DOM_LIMIT)
            next_loaded = max(curr_loaded, next_end)
            st.session_state[f"{key}__window_start"] = next_start
            st.session_state[f"{key}__window_end"] = next_end
            st.session_state[f"{key}__rows_loaded"] = next_loaded
            if req_start == curr_start and next_start < req_start:
                st.session_state[f"{key}__pending_action"] = {
                    "mode": "prepend",
                    "batch_start": next_start,
                    "batch_end": req_start,
                }
            else:
                st.session_state[f"{key}__pending_action"] = {"mode": "replace"}
        elif act == "seek_window":
            target_row = max(0, min(int(msg.get("target_row", 0)), max(0, target_cap - 1)))
            seek_span = min(_DATA_DOM_LIMIT, max(page_size * 2, 1_000))
            half = seek_span // 2
            next_start = max(0, target_row - half)
            next_end = min(target_cap, next_start + seek_span)
            if next_end == target_cap:
                next_start = max(0, next_end - seek_span)
            st.session_state[f"{key}__window_start"] = next_start
            st.session_state[f"{key}__window_end"] = next_end
            st.session_state[f"{key}__rows_loaded"] = max(curr_loaded, next_end)
            st.session_state[f"{key}__pending_action"] = {"mode": "seek"}

    # Re-read potentially updated window offsets after trigger callback
    window_start = int(st.session_state.get(f"{key}__window_start", window_start))
    window_end = int(st.session_state.get(f"{key}__window_end", window_end))
    loaded = int(st.session_state.get(f"{key}__rows_loaded", loaded))
    pending_action = st.session_state.pop(f"{key}__pending_action", None)

    if reset_view:
        mode = "replace"
        slice_start = window_start
        slice_end = window_end
    elif isinstance(pending_action, dict):
        mode = pending_action.get("mode", "replace")
        if mode in ("append", "prepend"):
            slice_start = int(pending_action.get("batch_start", window_start))
            slice_end = int(pending_action.get("batch_end", window_end))
        else:
            slice_start = window_start
            slice_end = window_end
    else:
        mode = "sync"
        slice_start = window_start
        slice_end = window_end

    st.caption(f"Showing {loaded:,} of {total_matching:,} rows")
    if total_matching > max_rows:
        st.caption(f"Showing first {max_rows:,} rows. Refine the filters or download the full dataset.")

    window_df = slice_table_window(df, order_idx, slice_start, slice_end, max_rows=max_rows)
    col_specs, row_records = format_window_records(window_df, column_config=column_config)

    rendered_ok = False
    if _INFINITE_COMPONENT is not None:
        try:
            payload: Dict[str, Any] = {
                "version_token": view_sig,
                "mode": mode,
                "reset_scroll": bool(reset_view),
                "columns": col_specs,
                "rows": row_records,
                "start_offset": window_start,
                "end_offset": window_end,
                "rows_loaded": loaded,
                "total_rows": total_matching,
                "target_cap": target_cap,
                "max_rows": max_rows,
                "height": int(height),
                "dom_limit": _DOM_WINDOW_LIMIT,
                "data_dom_limit": _DATA_DOM_LIMIT,
                "append": mode == "append",
            }
            if mode in ("append", "prepend"):
                payload["batch_start"] = slice_start
                payload["batch_end"] = slice_end
            _INFINITE_COMPONENT(
                key=comp_key,
                data=payload,
                height=int(height) + 4,
                on_action_change=_on_trigger,
            )
            rendered_ok = True
        except Exception:
            rendered_ok = False

    if not rendered_ok:
        # Option B fallback: growing window st.dataframe + full-width load-more button inside fragment
        fb_start = max(0, loaded - _DOM_WINDOW_LIMIT)
        fb_df = slice_table_window(df, order_idx, fb_start, loaded, max_rows=max_rows)
        st.dataframe(fb_df, width="stretch", hide_index=True, height=int(height), column_config=column_config)
        if loaded < target_cap:
            if st.button(f"Load {min(page_size, target_cap - loaded):,} more rows", width="stretch", key=f"{key}__load_more_btn"):
                new_loaded = min(target_cap, loaded + page_size)
                st.session_state[f"{key}__rows_loaded"] = new_loaded
                st.session_state[f"{key}__window_end"] = new_loaded
                st.session_state[f"{key}__window_start"] = max(0, new_loaded - _DATA_DOM_LIMIT)
                st.rerun(scope="fragment")
        else:
            st.caption(f"End of data - {total_matching:,} rows")

    _render_export_button(df, key, export_df_fn)


def render_infinite_table(
    df: pd.DataFrame,
    key: str,
    page_size: int = 500,
    max_rows: int = 50_000,
    height: int = 520,
    column_config: Optional[Dict[str, Any]] = None,
    sortable: bool = True,
    searchable: bool = True,
    export_df_fn: Optional[Callable[[], Any]] = None,
    small_styler_fn: Optional[Callable[[pd.DataFrame], Any]] = None,
) -> None:
    """
    Render small tables (<= 1,000 rows) identically with `st.dataframe`,
    and large tables (> 1,000 rows) via server-side infinite scroll inside `@st.fragment`.
    """
    if df is None or df.empty:
        st.info("No rows match.")
        return

    if len(df) <= _SMALL_TABLE_THRESHOLD:
        display_obj = small_styler_fn(df) if small_styler_fn is not None else df
        st.dataframe(display_obj, width="stretch", hide_index=True, column_config=column_config)
        _render_export_button(df, key, export_df_fn)
        return

    data_ver = compute_df_version(df)
    _render_infinite_fragment(
        df=df,
        key=key,
        data_ver=data_ver,
        page_size=int(page_size),
        max_rows=int(max_rows),
        height=int(height),
        column_config=column_config,
        sortable=sortable,
        searchable=searchable,
        export_df_fn=export_df_fn,
    )
