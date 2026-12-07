#!/bin/zsh
cd "${0:A:h}" || exit 1
.venv/bin/python start_moment.py
if [[ $? -ne 0 ]]; then
  read -r "?Press Return to close."
fi
