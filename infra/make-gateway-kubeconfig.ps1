param([int]$Hours = 8)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$ctx = kubectl config current-context
if ($ctx -ne "minikube") { throw "Context is '$ctx', not 'minikube'. Run: kubectl config use-context minikube" }
$out = Join-Path $PSScriptRoot "gateway.kubeconfig"
$server = kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}'
$caB64  = kubectl config view --minify --flatten -o jsonpath='{.clusters[0].cluster.certificate-authority-data}'
$token  = kubectl create token gateway-sa -n demo --duration="${Hours}h"
if (-not $token) { throw "Could not create token. Is the demo namespace set up? Run infra\reset.ps1" }
$ca = Join-Path $env:TEMP "gw-ca.crt"
[IO.File]::WriteAllBytes($ca, [Convert]::FromBase64String($caB64))
if (Test-Path $out) { Remove-Item $out }
kubectl config --kubeconfig=$out set-cluster minikube --server=$server --certificate-authority=$ca --embed-certs=true | Out-Null
kubectl config --kubeconfig=$out set-credentials gateway-sa --token=$token | Out-Null
kubectl config --kubeconfig=$out set-context gateway --cluster=minikube --user=gateway-sa --namespace=demo | Out-Null
kubectl config --kubeconfig=$out use-context gateway | Out-Null
Remove-Item $ca
Write-Host "Wrote $out (token valid ${Hours}h). Keep it out of git."
