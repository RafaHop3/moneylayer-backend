// MoneyLayer Dashboard JavaScript
const API_BASE_URL = '';

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    loadCooperados();
    loadCobrancas();
    loadMovimentacoes();
});

// Tab Navigation
function showTab(tabId) {
    document.querySelectorAll('.tab-content').forEach(tab => {
        tab.classList.remove('active');
    });
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.classList.remove('active');
    });
    
    document.getElementById(tabId).classList.add('active');
    event.target.classList.add('active');
    
    // Refresh data when switching tabs
    if (tabId === 'cooperados') loadCooperados();
    if (tabId === 'cobrancas') loadCobrancas();
    if (tabId === 'movimentacoes') loadMovimentacoes();
}

// Modal Functions
function openModal(modalId) {
    document.getElementById(modalId).style.display = 'block';
    
    // Load cooperados for cobranca dropdown
    if (modalId === 'cobranca-modal') {
        loadCooperadosDropdown();
        // Set default date to tomorrow
        const tomorrow = new Date();
        tomorrow.setDate(tomorrow.getDate() + 1);
        document.getElementById('cobranca-vencimento').valueAsDate = tomorrow;
    }
}

function closeModal(modalId) {
    document.getElementById(modalId).style.display = 'none';
    // Clear form
    const form = document.querySelector(`#${modalId} form`);
    if (form) form.reset();
    document.getElementById('cooperado-id').value = '';
    document.getElementById('cobranca-id').value = '';
}

// Close modal when clicking outside
window.onclick = function(event) {
    if (event.target.classList.contains('modal')) {
        event.target.style.display = 'none';
    }
}

// Toast Notification
function showToast(message, type = 'success') {
    const toast = document.getElementById('toast');
    toast.textContent = message;
    toast.className = `toast ${type} show`;
    setTimeout(() => {
        toast.classList.remove('show');
    }, 3000);
}

// Cooperados Functions
async function loadCooperados() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/cooperados/`);
        const cooperados = await response.json();
        
        const tbody = document.getElementById('cooperados-list');
        if (cooperados.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" style="text-align:center">Nenhum cooperado cadastrado</td></tr>';
            return;
        }
        
        tbody.innerHTML = cooperados.map(c => `
            <tr>
                <td>${c.id}</td>
                <td>${c.nome}</td>
                <td>${c.cpf || '-'}</td>
                <td>${c.telefone || '-'}</td>
                <td>R$ ${(parseFloat(c.saldo_devedor) || 0).toFixed(2)}</td>
                <td class="actions">
                    <button class="btn btn-primary btn-sm" onclick="editCooperado(${c.id})">Editar</button>
                    <button class="btn btn-danger btn-sm" onclick="deleteCooperado(${c.id})">Excluir</button>
                </td>
            </tr>
        `).join('');
    } catch (error) {
        console.error('Erro ao carregar cooperados:', error);
        showToast('Erro ao carregar cooperados', 'error');
    }
}

async function loadCooperadosDropdown() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/cooperados/`);
        const cooperados = await response.json();
        
        const select = document.getElementById('cobranca-cooperado');
        // Keep first option
        const firstOption = select.options[0];
        select.innerHTML = '';
        select.appendChild(firstOption);
        
        cooperados.forEach(c => {
            const option = document.createElement('option');
            option.value = c.id;
            option.textContent = `${c.nome} (ID: ${c.id})`;
            select.appendChild(option);
        });
    } catch (error) {
        console.error('Erro ao carregar dropdown:', error);
    }
}

async function saveCooperado(event) {
    event.preventDefault();
    
    const id = document.getElementById('cooperado-id').value;
    const data = {
        nome: document.getElementById('cooperado-nome').value,
        cpf: document.getElementById('cooperado-cpf').value,
        telefone: document.getElementById('cooperado-telefone').value,
        // Campos opcionais do schema
        nis: null,
        loas: null,
        microcefalia: null,
        matricula_correios: null,
        linha_financiamento: null,
        chefe_familia_solo: false
    };
    
    try {
        const url = id ? `${API_BASE_URL}/api/v1/cooperados/${id}` : `${API_BASE_URL}/api/v1/cooperados/`;
        const method = id ? 'PUT' : 'POST';
        
        const response = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
        
        if (response.ok) {
            showToast(id ? 'Cooperado atualizado!' : 'Cooperado criado!');
            closeModal('cooperado-modal');
            loadCooperados();
        } else {
            const error = await response.json();
            showToast(error.detail || 'Erro ao salvar', 'error');
        }
    } catch (error) {
        console.error('Erro:', error);
        showToast('Erro ao salvar cooperado', 'error');
    }
}

async function editCooperado(id) {
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/cooperados/${id}`);
        const cooperado = await response.json();
        
        document.getElementById('cooperado-id').value = cooperado.id;
        document.getElementById('cooperado-nome').value = cooperado.nome;
        document.getElementById('cooperado-cpf').value = cooperado.cpf || '';
        document.getElementById('cooperado-telefone').value = cooperado.telefone || '';
        
        document.getElementById('cooperado-modal-title').textContent = 'Editar Cooperado';
        openModal('cooperado-modal');
    } catch (error) {
        showToast('Erro ao carregar cooperado', 'error');
    }
}

async function deleteCooperado(id) {
    if (!confirm('Tem certeza que deseja excluir este cooperado?')) return;
    
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/cooperados/${id}`, {
            method: 'DELETE'
        });
        
        if (response.ok) {
            showToast('Cooperado excluído!');
            loadCooperados();
        } else {
            showToast('Erro ao excluir', 'error');
        }
    } catch (error) {
        showToast('Erro ao excluir', 'error');
    }
}

// Cobranças Functions
async function loadCobrancas() {
    try {
        // Get all cooperados first for name lookup
        const coopResponse = await fetch(`${API_BASE_URL}/api/v1/cooperados/`);
        const cooperados = await coopResponse.json();
        const coopMap = {};
        cooperados.forEach(c => coopMap[c.id] = c.nome);
        
        // Load cobrancas
        const response = await fetch(`${API_BASE_URL}/api/v1/cobrancas/`);
        const cobrancas = await response.json();
        
        const tbody = document.getElementById('cobrancas-list');
        if (cobrancas.length === 0) {
            tbody.innerHTML = '<tr><td colspan="8" style="text-align:center">Nenhuma cobrança cadastrada</td></tr>';
            return;
        }
        
        tbody.innerHTML = cobrancas.map(c => `
            <tr>
                <td>${c.id}</td>
                <td>${coopMap[c.cooperado_id] || 'ID: ' + c.cooperado_id}</td>
                <td>${c.descricao}</td>
                <td>R$ ${(parseFloat(c.valor) || 0).toFixed(2)}</td>
                <td>${c.data_vencimento}</td>
                <td class="${c.status === 'PAGO' ? 'status-pago' : 'status-pendente'}">${c.status}</td>
                <td>${c.pix_txid || '-'}</td>
                <td class="actions">
                    <button class="btn btn-primary btn-sm" onclick="editCobranca(${c.id})">Editar</button>
                    <button class="btn btn-danger btn-sm" onclick="deleteCobranca(${c.id})">Excluir</button>
                </td>
            </tr>
        `).join('');
    } catch (error) {
        console.error('Erro ao carregar cobranças:', error);
        document.getElementById('cobrancas-list').innerHTML = 
            '<tr><td colspan="8" style="text-align:center">Erro ao carregar cobranças</td></tr>';
    }
}

async function editCobranca(id) {
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/cobrancas/${id}`);
        const cobranca = await response.json();
        
        await loadCooperadosDropdown();
        
        document.getElementById('cobranca-id').value = cobranca.id;
        document.getElementById('cobranca-cooperado').value = cobranca.cooperado_id;
        document.getElementById('cobranca-descricao').value = cobranca.descricao;
        document.getElementById('cobranca-valor').value = cobranca.valor;
        document.getElementById('cobranca-vencimento').value = cobranca.data_vencimento;
        document.getElementById('cobranca-txid').value = cobranca.pix_txid || '';
        
        document.getElementById('cobranca-modal-title').textContent = 'Editar Cobrança';
        openModal('cobranca-modal');
    } catch (error) {
        showToast('Erro ao carregar cobrança', 'error');
    }
}

async function deleteCobranca(id) {
    if (!confirm('Tem certeza que deseja excluir esta cobrança?')) return;
    
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/cobrancas/${id}`, {
            method: 'DELETE'
        });
        
        if (response.ok) {
            showToast('Cobrança excluída!');
            loadCobrancas();
        } else {
            showToast('Erro ao excluir', 'error');
        }
    } catch (error) {
        showToast('Erro ao excluir', 'error');
    }
}

async function saveCobranca(event) {
    event.preventDefault();
    
    const id = document.getElementById('cobranca-id').value;
    const data = {
        cooperado_id: parseInt(document.getElementById('cobranca-cooperado').value),
        descricao: document.getElementById('cobranca-descricao').value,
        valor: parseFloat(document.getElementById('cobranca-valor').value),
        data_vencimento: document.getElementById('cobranca-vencimento').value,
        pix_txid: document.getElementById('cobranca-txid').value || null
    };
    
    try {
        const url = id ? `${API_BASE_URL}/api/v1/cobrancas/${id}` : `${API_BASE_URL}/api/v1/cobrancas/`;
        const method = id ? 'PUT' : 'POST';
        
        const response = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
        
        if (response.ok) {
            showToast(id ? 'Cobrança atualizada!' : 'Cobrança criada!');
            closeModal('cobranca-modal');
            loadCobrancas();
        } else {
            const error = await response.json();
            showToast(error.detail || 'Erro ao salvar', 'error');
        }
    } catch (error) {
        console.error('Erro:', error);
        showToast('Erro ao salvar cobrança', 'error');
    }
}

// Movimentações Functions
async function loadMovimentacoes() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/movimentacoes/`);
        const movimentacoes = await response.json();
        
        const tbody = document.getElementById('movimentacoes-list');
        if (movimentacoes.length === 0) {
            tbody.innerHTML = '<tr><td colspan="7" style="text-align:center">Nenhuma movimentação registrada</td></tr>';
            return;
        }
        
        // Get cooperados for name lookup
        const coopResponse = await fetch(`${API_BASE_URL}/api/v1/cooperados/`);
        const cooperados = await coopResponse.json();
        const coopMap = {};
        cooperados.forEach(c => coopMap[c.id] = c.nome);
        
        tbody.innerHTML = movimentacoes.map(m => {
            const valor = parseFloat(m.valor);
            return `
            <tr>
                <td>${m.id}</td>
                <td>${coopMap[m.cooperado_id] || 'ID: ' + m.cooperado_id}</td>
                <td>${m.tipo_taxa}</td>
                <td>R$ ${isNaN(valor) ? '0.00' : valor.toFixed(2)}</td>
                <td>${m.data_pagamento || '-'}</td>
                <td><span class="hash-short">${(m.hash_atual || '').substring(0, 16)}...</span></td>
                <td>${m.id_transacao_gateway ? '✓' : '-'}</td>
            </tr>
        `}).join('');
    } catch (error) {
        console.error('Erro:', error);
        document.getElementById('movimentacoes-list').innerHTML = 
            '<tr><td colspan="7" style="text-align:center">Erro ao carregar movimentações</td></tr>';
    }
}
