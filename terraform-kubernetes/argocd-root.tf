# resource "helm_release" "argocd_apps" {
#   name       = "argocd-apps"
#   repository = "https://argoproj.github.io/argo-helm"
#   chart      = "argocd-apps"
#   version    = var.argocd_apps_chart_version
#   namespace  = "argocd"

#   wait    = true
#   timeout = 300

#   values = [
#     yamlencode({
#       applications = {
#         root-app = {
#           namespace = "argocd"
#           project   = "default"

#           source = {
#             repoURL        = "https://github.com/hasanerol-git/renovate-eks-lab.git"
#             targetRevision = "main"
#             path           = "argocd/applications"
#           }

#           destination = {
#             server    = "https://kubernetes.default.svc"
#             namespace = "argocd"
#           }
#         }
#       }
#     })
#   ]

#   depends_on = [
#     helm_release.argocd
#   ]
# }