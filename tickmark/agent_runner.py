"""Entry point executed inside the sandbox: load the agent file, call audit(), print JSON."""
import importlib.util
import json
import logging
import sys
import warnings

warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)


def main():
    agent_path, workbook, k = sys.argv[1], sys.argv[2], int(sys.argv[3])
    spec = importlib.util.spec_from_file_location("miner_agent", agent_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    findings = mod.audit(workbook, k)
    print(json.dumps(findings[:k], default=str))


if __name__ == "__main__":
    main()
