<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <!-- Budget control + summary card -->
    <div class="card budget-card">
      <div class="budget-row">
        <div class="budget-control">
          <label class="budget-label" for="budget-slider">
            {{ t('restocking.budgetLabel') }}
          </label>
          <div class="budget-value">{{ currencySymbol }}{{ budget.toLocaleString() }}</div>
          <input
            id="budget-slider"
            class="budget-slider"
            type="range"
            :min="budgetMin"
            :max="budgetMax"
            :step="budgetStep"
            v-model.number="budget"
            :aria-valuemin="budgetMin"
            :aria-valuemax="budgetMax"
            :aria-valuenow="budget"
          />
          <div class="budget-range">
            <span>{{ currencySymbol }}{{ budgetMin.toLocaleString() }}</span>
            <span>{{ currencySymbol }}{{ budgetMax.toLocaleString() }}</span>
          </div>
          <p class="budget-caption">{{ t('restocking.budgetCaption') }}</p>
        </div>

        <div class="budget-summary">
          <div class="summary-item">
            <span class="summary-label">{{ t('restocking.summary.itemsSelected') }}</span>
            <span class="summary-value">{{ recommendations.length }}</span>
          </div>
          <div class="summary-item">
            <span class="summary-label">{{ t('restocking.summary.totalCost') }}</span>
            <span class="summary-value">{{ currencySymbol }}{{ totalCost.toLocaleString() }}</span>
          </div>
          <div class="summary-item">
            <span class="summary-label">{{ t('restocking.summary.remainingBudget') }}</span>
            <span class="summary-value" :class="{ ok: remainingBudget >= 0 }">
              {{ currencySymbol }}{{ remainingBudget.toLocaleString() }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <!-- Recommendations table -->
    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }}</h3>
          <button
            class="btn-primary"
            :disabled="!recommendations.length || placing"
            @click="placeOrder"
          >
            {{ placing ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="!recommendations.length" class="empty">
          {{ t('restocking.noRecommendations') }}
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.itemName') }}</th>
                <th>{{ t('restocking.table.category') }}</th>
                <th>{{ t('restocking.table.warehouse') }}</th>
                <th class="num">{{ t('restocking.table.onHand') }}</th>
                <th class="num">{{ t('restocking.table.forecast') }}</th>
                <th class="num">{{ t('restocking.table.gap') }}</th>
                <th class="num">{{ t('restocking.table.recommendedQty') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th>{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendations" :key="item.sku">
                <td><strong>{{ item.sku }}</strong></td>
                <td>{{ translateProductName(item.name) }}</td>
                <td>{{ item.category }}</td>
                <td>{{ item.warehouse }}</td>
                <td class="num">{{ item.quantity_on_hand }}</td>
                <td class="num">{{ item.forecasted_demand }}</td>
                <td class="num">{{ item.gap }}</td>
                <td class="num"><strong>{{ item.recommended_qty }}</strong></td>
                <td class="num">{{ currencySymbol }}{{ item.unit_cost.toFixed(2) }}</td>
                <td class="num">{{ currencySymbol }}{{ item.total_cost.toLocaleString() }}</td>
                <td>{{ item.lead_time_days }} {{ t('restocking.table.days') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-if="successMessage" class="success-banner">
        <span>{{ successMessage }}</span>
        <router-link to="/orders" class="banner-link">{{ t('restocking.viewInOrders') }}</router-link>
      </div>
      <div v-if="submitError" class="error">{{ submitError }}</div>
    </div>
  </div>
</template>

<script>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'

// Debounce timer is module-scoped so multiple slider drags collapse into a
// single network request — keeps the demo snappy without lodash.
let debounceHandle = null

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, translateProductName } = useI18n()
    const { selectedLocation, selectedCategory } = useFilters()

    // Budget is in whole dollars/yen; min/max chosen to give the slider
    // enough resolution without making single-step drags imperceptible.
    const budgetMin = 0
    const budgetMax = 250000
    const budgetStep = 500
    const budget = ref(50000)

    const recommendations = ref([])
    const loading = ref(false)
    const error = ref(null)
    const placing = ref(false)
    const successMessage = ref('')
    const submitError = ref('')

    const currencySymbol = computed(() => currentCurrency.value === 'JPY' ? '¥' : '$')

    const totalCost = computed(() =>
      recommendations.value.reduce((sum, item) => sum + item.total_cost, 0)
    )
    const remainingBudget = computed(() => Math.max(0, budget.value - totalCost.value))

    const fetchRecommendations = async () => {
      // Clear stale "submitted" banners as soon as the user changes inputs —
      // otherwise an old success message lingers above a brand new table.
      successMessage.value = ''
      submitError.value = ''

      try {
        loading.value = true
        error.value = null
        const data = await api.getRestockingRecommendations({
          budget: budget.value,
          warehouse: selectedLocation.value,
          category: selectedCategory.value
        })
        recommendations.value = data.items || []
      } catch (err) {
        error.value = 'Failed to load restocking recommendations: ' + (err.message || err)
        recommendations.value = []
      } finally {
        loading.value = false
      }
    }

    // Debounced wrapper used by slider input — 200ms feels responsive while
    // still skipping intermediate values when the user drags quickly.
    const scheduleFetch = () => {
      if (debounceHandle) clearTimeout(debounceHandle)
      debounceHandle = setTimeout(fetchRecommendations, 200)
    }

    watch(budget, scheduleFetch)
    watch([selectedLocation, selectedCategory], fetchRecommendations)

    const placeOrder = async () => {
      if (!recommendations.value.length) return
      placing.value = true
      submitError.value = ''
      successMessage.value = ''
      try {
        await api.submitRestockingOrder({
          budget: budget.value,
          items: recommendations.value.map(item => ({
            sku: item.sku,
            quantity: item.recommended_qty,
            unit_cost: item.unit_cost
          }))
        })
        successMessage.value = t('restocking.placed')
        // After submitting, the user usually wants to see the *next* set of
        // recommendations against their (now smaller, hypothetically) needs.
        // Re-fetching also clears the table if the new recommendations land
        // outside the budget.
        await fetchRecommendations()
      } catch (err) {
        submitError.value = t('restocking.placeError') + ' ' + (err.message || '')
      } finally {
        placing.value = false
      }
    }

    onMounted(fetchRecommendations)

    return {
      t,
      translateProductName,
      currencySymbol,
      budget,
      budgetMin,
      budgetMax,
      budgetStep,
      recommendations,
      totalCost,
      remainingBudget,
      loading,
      error,
      placing,
      placeOrder,
      successMessage,
      submitError
    }
  }
}
</script>

<style scoped>
.budget-card {
  padding: 1.5rem;
}

.budget-row {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 2rem;
  align-items: stretch;
}

.budget-control {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.budget-label {
  font-size: 0.75rem;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.budget-value {
  font-size: 2.25rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.025em;
}

.budget-slider {
  width: 100%;
  margin-top: 0.5rem;
  accent-color: #2563eb;
}

.budget-range {
  display: flex;
  justify-content: space-between;
  font-size: 0.75rem;
  color: #94a3b8;
}

.budget-caption {
  font-size: 0.8125rem;
  color: #64748b;
  margin-top: 0.25rem;
}

.budget-summary {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding: 1rem;
  background: #f8fafc;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
}

.summary-item {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
}

.summary-label {
  font-size: 0.75rem;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  font-weight: 600;
}

.summary-value {
  font-size: 1.125rem;
  font-weight: 700;
  color: #0f172a;
}

.summary-value.ok {
  color: #059669;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1rem;
  padding-bottom: 0.875rem;
  border-bottom: 1px solid #e2e8f0;
}

.btn-primary {
  background: #2563eb;
  color: white;
  border: none;
  padding: 0.625rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
}

.btn-primary:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.empty {
  padding: 2rem;
  text-align: center;
  color: #64748b;
  font-size: 0.9375rem;
}

th.num,
td.num {
  text-align: right;
}

.success-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  background: #d1fae5;
  border: 1px solid #6ee7b7;
  color: #065f46;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  margin-top: 1rem;
  font-size: 0.875rem;
  font-weight: 500;
}

.banner-link {
  color: #065f46;
  text-decoration: underline;
  font-weight: 600;
}

.banner-link:hover {
  color: #064e3b;
}

@media (max-width: 768px) {
  .budget-row {
    grid-template-columns: 1fr;
  }
}
</style>
