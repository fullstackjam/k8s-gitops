"""Validate platform custom resources with the exact CRDs rendered by Helm."""
from pathlib import Path
import sys

from jsonschema import Draft7Validator
import yaml


def docs(path):
    return yaml.load_all(path.read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))


work = Path(sys.argv[1])
schemas = {(d["spec"]["names"]["kind"], d["spec"]["group"] + "/" + v["name"]):
           v["schema"]["openAPIV3Schema"]
           for chart in ("external-secrets", "cert-manager", "ciliumloadbalancerippools", "ciliuml2announcementpolicies")
           for d in docs(work / (chart + ".yaml")) if d and d.get("kind") == "CustomResourceDefinition"
           for v in d["spec"]["versions"] if v["served"]}
count = 0
for resource in docs(work / "cluster.yaml"):
    if resource and resource["kind"] in {"ClusterIssuer", "Certificate", "SecretStore", "ExternalSecret", "CiliumLoadBalancerIPPool", "CiliumL2AnnouncementPolicy"}:
        key = (resource["kind"], resource["apiVersion"])
        Draft7Validator(schemas[key]).validate(resource)
        count += 1
if count != 8:
    raise SystemExit(f"Expected eight certificate, identity and network bindings, found {count}")
print(f"Validated {count} resources against chart CRDs")
