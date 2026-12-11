$global:pass = 0; $global:fail = 0
$kcfg = @(); $as = @()
if ($env:GATEWAY_KUBECONFIG) { $kcfg = @("--kubeconfig", $env:GATEWAY_KUBECONFIG); Write-Host "Mode: real service-account token" }
else { $as = @("--as=system:serviceaccount:demo:gateway-sa"); Write-Host "Mode: impersonation" }
$app = & kubectl @kcfg -n demo get deploy -o jsonpath='{.items[0].metadata.name}' 2>$null
if (-not $app) { Write-Host "No deployment found in demo, or cluster unreachable. Run reset.ps1 first." -ForegroundColor Red; exit 2 }
Write-Host "Target deployment: demo/$app"

function Check($want, $verb, $res, $ns, $sub = "") {
  $a = @("auth","can-i",$verb,$res)
  if ($ns)  { $a += @("-n",$ns) }
  if ($sub) { $a += "--subresource=$sub" }
  $got = (& kubectl @kcfg @as @a 2>$null | Select-Object -First 1)
  $label = "$verb $res" + $(if ($sub) { "/$sub" } else { "" }) + " ($ns)"
  if ($got -eq $want) { $global:pass++; Write-Host ("  PASS  {0,-3} {1}" -f $want, $label) -ForegroundColor Green }
  else { $global:fail++; Write-Host ("  FAIL  want={0} got={1}  {2}" -f $want, $got, $label) -ForegroundColor Red }
}

Write-Host "== Must be ALLOWED (demo) =="
Check yes get    deployments        demo
Check yes list   deployments        demo
Check yes patch  "deployments/$app" demo
Check yes get    "deployments/$app" demo scale
Check yes patch  "deployments/$app" demo scale
Check yes get    pods               demo
Check yes list   pods               demo
Check yes get    pods               demo log
Write-Host "== Must be DENIED =="
Check no  patch  "deployments/some-other-app" demo
Check no  delete deployments        demo
Check no  create deployments        demo
Check no  delete pods               demo
Check no  get    secrets            demo
Check no  list   secrets            demo
Check no  create pods               demo exec
Check no  patch  configmaps         demo
Check no  create rolebindings       demo
Check no  get    deployments        other
Check no  patch  deployments        other
Check no  get    pods               other
Check no  get    pods               kube-system
Check no  get    secrets            kube-system
Check no  get    nodes              ""
Write-Host ""
Write-Host "Result: $($global:pass) passed, $($global:fail) failed"
if ($global:fail -ne 0) { exit 1 }
