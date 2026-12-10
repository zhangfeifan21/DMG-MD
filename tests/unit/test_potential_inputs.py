"""Exercise potential startup diagnostics through dmg-md, before GPU selection."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


MODEL = ('2\nLattice="16 0 0 0 16 0 0 0 16" Properties=species:S:1:pos:R:3\n'
         'Cu 0 0 0\nNi 2 0 0\n')
EAM = 'eam/alloy 2 Cu Ni\ncomment\ncomment\n2 Cu Ni\n2 1.0 2 1.0 2.0\n29 63.546 3.615 fcc\n0.0 0.0\n0.0 0.0\n28 58.693 3.520 fcc\n0.0 0.0\n0.0 0.0\n0.0 0.0\n0.0 0.0\n0.0 0.0\n'
LJ = "lj 2 Ni Cu\n0.01 2.5 6.0\n0.015 2.6 6.0\n0.015 2.6 6.0\n0.02 2.7 6.0\n"
NEP = "nep4 2 Cu Ni\n"


def check(candidate, name, header, command, message, location, model=MODEL):
    with TemporaryDirectory(prefix="dmgmd-potential-") as tmp:
        job = Path(tmp)
        (job/"force.txt").write_text(header)
        (job/"model.xyz").write_text(model)
        (job/"run.in").write_text(command + "\nensemble nve\ndump_thermo 1\nrun 1\n")
        env = dict(os.environ, CUDA_VISIBLE_DEVICES="", OMPI_MCA_pml_ucx_tls="any",
                   OMPI_MCA_pml_ucx_devices="any", UCX_TLS="self,sm")
        result = subprocess.run([candidate], cwd=job, env=env, capture_output=True,
                                text=True, timeout=30)
        log = result.stdout + result.stderr
        assert result.returncode == 1, (name, result.returncode, log)
        for required in ("category=input", message, location):
            assert required in log, (name, required, log)
        assert "DMGMD_TIMING" not in log and "DMGMD_MPI rank=" not in log, (name, log)
        assert {p.name for p in job.iterdir()} == {"force.txt", "model.xyz", "run.in"}, name
        print(f"{name}: {command!r} exit={result.returncode} {log.strip()}")


def main():
    candidate = Path(sys.argv[1]).resolve()
    decl = "potential force.txt"
    check(candidate, "eam-missing-grid", "eam/alloy 2 Cu Ni\ncomment\ncomment\n2 Cu Ni\n", decl, "missing eam/alloy setfl grid", "force.txt:5")
    check(candidate, "eam-bad-grid", "eam/alloy 2 Cu Ni\ncomment\ncomment\n2 Cu Ni\n1 0.1 2 0.1 2.0\n", decl, "invalid eam/alloy setfl grid", "force.txt:5")
    check(candidate, "eam-truncated-table", "eam/alloy 1 Cu\ncomment\ncomment\n1 Cu\n2 0.1 2 0.1 2.0\n29 63.546 3.615 fcc\n0.0\n", decl, "truncated eam/alloy setfl table", "force.txt:8")
    check(candidate, "lj-missing-row", "lj 2 Ni Cu\n0.01 2.5 6.0\n", decl, "missing lj pair parameters", "force.txt:3")
    check(candidate, "lj-bad-columns", "lj 1 Cu\n0.01 2.5\n", decl, "require 3 values", "force.txt:2")
    check(candidate, "lj-bad-cutoff", "lj 1 Cu\n0.01 2.5 0.0\n", decl, "cutoff > 0", "force.txt:2")
    check(candidate, "lj-bad-number", "lj 1 Cu\n0.01 nan 5.0\n", decl, "lj sigma", "force.txt:2")
    for name, header in (("lj",LJ), ("nep",NEP)):
        check(candidate, name+"-limit", header, decl+" 400", "only supported for eam/alloy", "force.txt:1")
    for limit in ("0","1025","-1"):
        check(candidate,"range-"+limit,EAM,decl+" "+limit,"in [1, 1024]","force.txt:1")
    check(candidate,"non-integer",EAM,decl+" 1.5","max_neighbor should be an integer","run.in:1")
    check(candidate,"extra-argument",EAM,decl+" 400 extra","expected potential <file>","run.in:1")
    check(candidate,"missing-file",EAM,"potential","expected potential <file>","run.in:1")
    check(candidate,"repeat-declaration",LJ,decl+"\n"+decl,"multiple potential commands","run.in:2")
    check(candidate,"unknown-potential","mystery 2 Cu Ni\n",decl,"unknown potential type 'mystery'","force.txt:1")
    check(candidate,"missing-element","lj 2 Cu\n",decl,"atom-symbol count mismatch","force.txt:1")
    check(candidate,"extra-element","lj 1 Cu Ni\n",decl,"atom-symbol count mismatch","force.txt:1")
    check(candidate,"repeat-element","nep4 2 Cu Cu\n",decl,"duplicate potential element 'Cu'","force.txt:1")
    check(candidate,"setfl-order",EAM.replace("2 Cu Ni\n","2 Ni Cu\n",1),decl,"must match","force.txt:4")
    check(candidate,"setfl-missing","eam/alloy 2 Cu Ni\ncomment\ncomment\n",decl,"missing eam/alloy","force.txt:4")
    check(candidate,"unmapped-atom","lj 1 Cu\n0.01 2.5 6.0\n",decl,"species 'Ni'","model.xyz:4")
    check(candidate,"repeat-field",LJ,decl,"duplicate Properties field 'species'","model.xyz:2",
          MODEL.replace("species:S:1", "species:S:1:species:S:1"))
    check(candidate,"missing-field",LJ,decl,"Properties should contain species and pos","model.xyz:2",
          MODEL.replace(":pos:R:3", ""))
    check(candidate,"short-position",LJ,decl,"pos should have three components","model.xyz:2",
          MODEL.replace("pos:R:3", "pos:R:1"))


if __name__ == "__main__":
    main()
