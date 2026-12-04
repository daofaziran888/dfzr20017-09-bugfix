import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import ProjectOrderView from '@/views/ProjectOrderView.vue'
import ProofingPermitsView from '@/views/ProofingPermitsView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/proofing-permits', name: 'proofing-permits', component: ProofingPermitsView },
    { path: '/project-order/:projectId', name: 'project-order', component: ProjectOrderView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
