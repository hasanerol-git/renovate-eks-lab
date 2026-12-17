# lifecycle: app-name=argo-cd
# lifecycle: app-version=3.6.6

resource "helm_release" "argocd" {
  name             = "argocd"
  repository       = "https://argoproj.github.io/argo-helm"
  chart            = "argo-cd"
  version          = "10.20.11"
  namespace        = "argocd"
  create_namespace = true

  wait    = true
  timeout = 600
  atomic  = true

  values = [
    yamlencode({
      global = {
        image = {
          tag = "v3.6.2"
        }
      }

      controller = {
        replicas = 1
      }

      server = {
        replicas = 1

        service = {
          type = "ClusterIP"
        }
      }

      repoServer = {
        replicas = 1
      }

      applicationSet = {
        replicas = 1
      }

      redis-ha = {
        enabled = false
      }

      redis = {
        enabled = true
      }

      dex = {
        enabled = false
      }

      notifications = {
        enabled = false
      }
    })
  ]
}