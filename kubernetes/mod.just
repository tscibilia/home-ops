set default-script
set quiet
set script-interpreter := ['bash', '-euo', 'pipefail']
set shell := ['bash', '-euo', 'pipefail', '-c']

kubernetes_dir := justfile_dir() + '/kubernetes'

[private]
[script]
default:
    just -l kube

[doc('Write local OCI credentials for the private ocharted proxy (needed by flate)')]
[script]
registry-auth:
    just check-tools akeyless jq
    config="${FLATE_REGISTRY_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/flate/registry.json}"
    host="$(grep -rhoE 'oci://ocharted\.[^/]+' "{{ kubernetes_dir }}/apps" | sed 's|oci://||' | sort -u | head -1)"
    if [[ -z "$host" ]]; then just log fatal "No ocharted host found in OCIRepository urls"; fi
    mkdir -p "$(dirname "$config")"
    umask 077
    akeyless get-secret-value --name /kubernetes/ocharted --json \
        | jq -r 'if type=="object" and has("/kubernetes/ocharted") then .["/kubernetes/ocharted"] else . end' \
        | jq -r 'if type=="string" then fromjson else . end' \
        | jq --arg host "$host" '{auths: {($host): {auth: ((.OCHARTED_USERNAME + ":" + .OCHARTED_PASSWORD) | @base64)}}}' \
        > "$config"
    just log info "Wrote OCI registry credentials" "host" "$host" "path" "$config"

[doc('Apply local Flux Kustomization')]
[script]
apply-ks ns ks:
    just check-tools flate kubectl
    just kube render-local-ks "{{ ns }}" "{{ ks }}" | kubectl apply --server-side --field-manager=kustomize-controller -f /dev/stdin

[doc('Delete local Flux Kustomization')]
[script]
delete-ks ns ks:
    just check-tools flate kubectl
    just kube render-local-ks "{{ ns }}" "{{ ks }}" | kubectl delete -f /dev/stdin

[doc('Browse a PVC')]
[script]
browse-pvc ns claim:
    just check-tools kubectl
    kubectl run -n {{ ns }} "browse-pvc-{{ claim }}" -it --rm --restart=Never \
        --image=mirror.gcr.io/alpine:latest \
        --overrides='{"spec":{"containers":[{"name":"browse-pvc-{{ claim }}","image":"mirror.gcr.io/alpine:latest","stdin":true,"tty":true,"command":["/bin/sh"],"workingDir":"/mnt","volumeMounts":[{"mountPath":"/mnt","name":"data"}]}],"volumes":[{"name":"data","persistentVolumeClaim":{"claimName":"{{ claim }}"}}]}}'

[doc('Open a shell on a node')]
[script]
debug-node node:
    just check-tools kubectl
    trap 'kubectl delete pod -n default -l app.kubernetes.io/managed-by=kubectl-debug --field-selector spec.nodeName={{ node }} --ignore-not-found --wait=false' EXIT
    kubectl debug node/{{ node }} -n default -it --image=mirror.gcr.io/alpine:latest --profile=sysadmin

[doc('Prune pods in Failed, Pending, or Succeeded state')]
[script]
prune-pods:
    just check-tools kubectl
    for phase in Failed Pending Succeeded; do \
        kubectl delete pods -A --field-selector status.phase="$phase" --ignore-not-found=true; \
    done

[arg('resource', pattern='hr|ks|gitrepo|ocirepo|es')]
[doc('Sync a resource')]
[script]
sync resource ns='' app='':
    just check-tools kubectl
    _annotate() {
        local ns="$1" name="$2"
        if [ "{{ resource }}" = "es" ]; then
            kubectl -n "$ns" annotate --overwrite externalsecret "$name" "force-sync=$(date +%s)"
        else
            kubectl -n "$ns" annotate --field-manager flux-client-side-apply --overwrite {{ resource }} "$name" \
                "reconcile.fluxcd.io/requestedAt=$(date +%s)" \
                "reconcile.fluxcd.io/forceAt=$(date +%s)"
        fi
    }
    if [ -n "{{ ns }}" ] && [ -n "{{ app }}" ]; then
        _annotate "{{ ns }}" "{{ app }}"
    else
        kubectl get {{ resource }} --no-headers -A | while read -r ns app _; do
            _annotate "$ns" "$app"
        done
    fi

[doc('Force a HelmRelease to reconcile from Source')]
[script]
reconcile-hr ns='' app='':
    just check-tools kubectl flux
    if [ -n "{{ ns }}" ] && [ -n "{{ app }}" ]; then
        flux reconcile helmrelease "{{ app }}" -n "{{ ns }}" --with-source
    else
        kubectl get hr --all-namespaces --no-headers | while read -r ns app _; do
            flux reconcile helmrelease "$app" -n "$ns" --with-source
        done
    fi

[doc('Restart all failed Flux HelmReleases')]
[script]
restart-hr:
    just check-tools kubectl flux
    kubectl get hr --all-namespaces | grep False | awk '{print $2, $1}' | while read -r name namespace; do \
        flux suspend helmrelease "$name" -n "$namespace"; \
        flux resume helmrelease "$name" -n "$namespace"; \
    done

[doc('Force a Kustomization to reconcile from Source')]
[script]
reconcile-ks ns='' app='':
    just check-tools kubectl flux
    if [ -n "{{ ns }}" ] && [ -n "{{ app }}" ]; then
        flux reconcile kustomization "{{ app }}" -n "{{ ns }}" --with-source
    else
        kubectl get ks --all-namespaces --no-headers | while read -r ns app _; do
            flux reconcile kustomization "$app" -n "$ns" --with-source
        done
    fi

[doc('Restart all failed Flux Kustomizations')]
[script]
restart-ks:
    just check-tools kubectl flux
    kubectl get ks --all-namespaces | grep False | awk '{print $2, $1}' | while read -r name namespace; do \
        flux suspend kustomization "$name" -n "$namespace"; \
        flux resume kustomization "$name" -n "$namespace"; \
    done

[doc('Trigger a manual Kopiur snapshot')]
[script]
snapshot ns app:
    just check-tools kopiur
    kopiur snapshot now --policy {{ app }} -n {{ ns }} --wait --logs

[doc('Restore a Kopiur snapshot for an app (in-place, direct-to-PVC, optional offset)')]
[script]
restore ns app offset='0':
    just check-tools kubectl kopiur
    flux -n {{ ns }} suspend kustomization {{ app }}
    flux -n {{ ns }} suspend helmrelease {{ app }}
    kubectl -n {{ ns }} get deploy,sts -l app.kubernetes.io/name={{ app }} -o name \
        | xargs -r -I{} kubectl -n {{ ns }} scale {} --replicas=0
    kubectl -n {{ ns }} wait pod --for=delete --selector="app.kubernetes.io/name={{ app }}" --timeout=5m
    kopiur restore --from-policy {{ app }} --to-pvc {{ app }} -n {{ ns }} --wait --logs --offset {{ offset }}
    flux -n {{ ns }} resume kustomization {{ app }}
    flux -n {{ ns }} resume helmrelease {{ app }}
    flux -n {{ ns }} reconcile helmrelease {{ app }} --force
    kubectl -n {{ ns }} wait pod --for=condition=ready --selector="app.kubernetes.io/name={{ app }}" --timeout=5m

[doc('Restart network stack in dependency order')]
[script]
restart-network:
    just check-tools kubectl
    just log info "Restarting CoreDNS..."
    kubectl rollout restart deployment/coredns -n kube-system
    kubectl rollout status deployment/coredns -n kube-system --timeout=120s
    just log info "Restarting Cilium..."
    kubectl rollout restart daemonset/cilium -n kube-system
    kubectl rollout restart deployment/cilium-operator -n kube-system
    kubectl rollout status daemonset/cilium -n kube-system --timeout=180s
    kubectl rollout status deployment/cilium-operator -n kube-system --timeout=60s
    just log info "Restarting External-DNS..."
    kubectl rollout restart deployment/external-dns -n network
    kubectl rollout status deployment/external-dns -n network --timeout=120s
    just log info "Restarting unifi-dns..."
    kubectl rollout restart deployment/unifi-dns -n network
    kubectl rollout status deployment/unifi-dns -n network --timeout=120s
    just log info "Restarting Envoy-Gateway..."
    kubectl rollout restart deployment/envoy-gateway -n network
    kubectl rollout status deployment/envoy-gateway -n network --timeout=120s
    just log info "Restarting Envoy gateways..."
    kubectl rollout restart deployment/envoy-internal deployment/envoy-external -n network
    kubectl rollout status deployment/envoy-internal -n network --timeout=120s
    kubectl rollout status deployment/envoy-external -n network --timeout=120s
    just log info "Network stack restart complete"

[private]
[script]
render-local-ks ns ks:
    flate build ks -n "{{ ns }}" -o yaml "{{ ks }}"
