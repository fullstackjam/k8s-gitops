{
  description = "k8s-gitops operator shell";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/505a3d0ea1cff0c36bfe65abd7497257969d9071";
  outputs = { nixpkgs, ... }:
    let
      systems = [ "aarch64-darwin" "x86_64-darwin" "aarch64-linux" "x86_64-linux" ];
    in {
      devShells = nixpkgs.lib.genAttrs systems (system:
        let
          pkgs = import nixpkgs {
            inherit system;
            config.allowUnfreePredicate = p: nixpkgs.lib.getName p == "terraform";
          };
        in {
          default = pkgs.mkShell {
            packages = with pkgs; [
              age ansible curl fluxcd git gnumake jq kubeconform kubectl
              kubernetes-helm openssh restic shellcheck sops perl terraform yq-go
              (python3.withPackages (ps: [ ps.bcrypt ps.pyyaml ps.jsonschema ps.markdown ps.mkdocs ps.mkdocs-material ]))
            ];
          };
        });
    };
}
