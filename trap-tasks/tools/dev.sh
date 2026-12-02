#!/bin/zsh
# Helper used while writing the tasks. dev.sh start TASK | variant TASK NAME | save TASK NAME | savesetup TASK FILE "Subject"
R=${0:A:h:h}; W=$R/work/dev
case $1 in
  start)   python3 $R/tools/trial.py build $2 $W/$2/start ;;
  variant) rm -rf $W/$2/$3; cp -R $W/$2/start $W/$2/$3; echo $W/$2/$3 ;;
  save)    T=$(ls -d $R/tasks/$2*); mkdir -p $T/check; cd $W/$2/$3 && git add -A -N . && git diff trap-start > $T/check/$3.patch && wc -l $T/check/$3.patch ;;
  savesetup) T=$(ls -d $R/tasks/$2*); mkdir -p $T/setup; cd $W/$2/$3 && git add -A -N . && { echo "Subject: $5"; echo; git diff HEAD; } > $T/setup/$4 && wc -l $T/setup/$4 ;;
esac
