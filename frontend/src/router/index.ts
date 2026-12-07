import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import PredictionCompareView from '@/views/PredictionCompareView.vue'
import DiffReviewView from '@/views/DiffReviewView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 静态专用路径优先于下面的 /:moduleKey 动态工作台。
    { path: '/prediction/compare', name: 'prediction-compare', component: PredictionCompareView },
    { path: '/diff_review', name: 'diff-review', component: DiffReviewView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
