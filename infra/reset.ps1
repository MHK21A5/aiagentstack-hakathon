$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$ctx = kubectl config current-context
if ($ctx -ne "minikube") { throw "Context is $ctx, not minikube. Aborting." }
kubectl cluster-info --request-timeout=5s | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Cluster not reachable. Run: minikube start" }
kubectl delete ns demo other --ignore-not-found --wait=true
if ($LASTEXITCODE -ne 0) { throw "Delete failed" }
foreach ($f in "00-namespaces.yaml","10-web.yaml","20-rbac.yaml") {
  kubectl apply -f $f
  if ($LASTEXITCODE -ne 0) { throw "Apply failed: $f" }
}
kubectl -n demo wait --for=condition=available deployment --all --timeout=120s
if ($LASTEXITCODE -ne 0) { throw "Deployment not ready" }
Write-Host "Reset complete."
kubectl -n demo get deploy,pods
