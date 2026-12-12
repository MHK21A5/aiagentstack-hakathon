param([int]$Hours = 8)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$ctxOutput = & kubectl config current-context 2>$null
$contextExitCode = $LASTEXITCODE
$ctx = (($ctxOutput | Select-Object -First 1) -join "").Trim()
if ($contextExitCode -ne 0 -or $ctx -ne "minikube") {
  throw "Current kubectl context is '$ctx', not 'minikube'. Run: minikube start"
}

& kubectl cluster-info --request-timeout=5s | Out-Null
if ($LASTEXITCODE -ne 0) {
  throw "Minikube cluster is unreachable. Run: minikube start"
}

$rawConfigJson = (& kubectl config view --minify --raw -o json | Out-String)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($rawConfigJson)) {
  throw "Failed to read current minikube cluster configuration."
}

$kubeConfig = $rawConfigJson | ConvertFrom-Json
$cluster = $kubeConfig.clusters[0].cluster
$server = $cluster.server
if ([string]::IsNullOrWhiteSpace($server)) {
  throw "Minikube server URL not found in kubectl config."
}

$hostServer = $server
$containerServer = $server
$containerTlsServerNameYaml = ""
$serverUri = [Uri]$server
if ($serverUri.Host -in @("127.0.0.1", "localhost", "::1", "[::1]")) {
  # Keep the host config usable for local tests; route only the container copy
  # through Docker's host gateway and verify TLS against Minikube's original IP.
  $containerTlsServerName = $serverUri.Host.Trim('[', ']')
  $serverBuilder = [UriBuilder]$serverUri
  $serverBuilder.Host = "host.docker.internal"
  $containerServer = $serverBuilder.Uri.AbsoluteUri.TrimEnd('/')
  $containerTlsServerNameYaml = "      tls-server-name: $containerTlsServerName`n"
}

$caData = $cluster.'certificate-authority-data'
if ([string]::IsNullOrWhiteSpace($caData)) {
  $caFile = $cluster.'certificate-authority'
  if ([string]::IsNullOrWhiteSpace($caFile) -or -not (Test-Path $caFile)) {
    throw "Minikube certificate-authority-data and certificate-authority file were not found."
  }
  $caData = [Convert]::ToBase64String([IO.File]::ReadAllBytes($caFile))
}

$token = (& kubectl create token gateway-sa -n demo "--duration=$($Hours)h" 2>$null | Select-Object -First 1)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($token)) {
  throw "Failed to create token for ServiceAccount demo/gateway-sa. Run .\infra\reset.ps1 first."
}
$token = $token.Trim()

$hostOutPath = Join-Path $PSScriptRoot "gateway.kubeconfig"
$containerOutPath = Join-Path $PSScriptRoot "gateway.container.kubeconfig"
$yamlTemplate = @"
apiVersion: v1
kind: Config
clusters:
  - name: minikube
    cluster:
      server: __SERVER__
__TLS_SERVER_NAME__
      certificate-authority-data: $caData
contexts:
  - name: gateway
    context:
      cluster: minikube
      user: gateway-sa
      namespace: demo
current-context: gateway
users:
  - name: gateway-sa
    user:
      token: $token
"@
$hostYaml = $yamlTemplate.Replace("__SERVER__", $hostServer).Replace("__TLS_SERVER_NAME__", "")
$containerYaml = $yamlTemplate.Replace("__SERVER__", $containerServer).Replace("__TLS_SERVER_NAME__", $containerTlsServerNameYaml)
[IO.File]::WriteAllText($hostOutPath, $hostYaml, [System.Text.UTF8Encoding]::new($false))
[IO.File]::WriteAllText($containerOutPath, $containerYaml, [System.Text.UTF8Encoding]::new($false))
Write-Host "Wrote host and container kubeconfig files for demo/gateway-sa (token expires in $($Hours)h; rerun this script when expired)."
