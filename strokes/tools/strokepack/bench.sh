#!/bin/bash
# Time old and new stroke files in fresh processes, here and on a phone.
#   strokes/tools/strokepack/bench.sh SHIPPED.hzb.gz FULL.hzb.gz PACK.hzp [adb serial]
# Columns: open ms | first character ms | next character: median, 95th percentile, median once warmed up | memory kept MB | open again ms
set -e
cd "$(dirname "$0")/../.."
OUT=build/strokepack-bench; mkdir -p $OUT/classes
STD=$(find ~/.gradle/caches/modules-2 -name "kotlin-stdlib-2.4.10.jar" | head -1)
K=../kotlin; CP=$K/codec/build/classes/kotlin/jvm/main:$K/codec/build/classes/kotlin/jvm/test:$K/core/build/classes/kotlin/jvm/main:$STD
MAIN=engineering.carr.strokes.codec.PackBenchmark
# in both sets, common to rare, 60 characters
TEXT=${TEXT:-的我爱你好学中国人大来时会说生年能对出发面经理现实开门问题电话天气高兴谢朋友喜欢觉得漂亮便宜贵龍體鬱麗靈聽寫讀書點邊過還這}
run() { # label, runner...
  local label=$1; shift
  for _ in 1 2 3 4 5 6 7; do "$@" | grep RESULT | cut -d' ' -f2-; done |
    awk -v l="$label" '{for(i=1;i<=NF;i++)a[i,NR]=$i;n=NF} END{printf "%-26s",l; for(i=1;i<=n;i++){m=0;for(j=1;j<=NR;j++)v[j]=a[i,j]+0; for(j=1;j<=NR;j++)for(k=j+1;k<=NR;k++)if(v[k]<v[j]){t=v[j];v[j]=v[k];v[k]=t}; printf " %9.3f",v[int((NR+1)/2)]}; print ""}'
}
if [ -z "$4" ]; then
  run "desktop shipped" java -cp $CP $MAIN old $1 $TEXT
  run "desktop full, old" java -cp $CP $MAIN old $2 $TEXT
  run "desktop full, pack" java -cp $CP $MAIN new $3 $TEXT
else
  D8=$(ls -d ~/Library/Android/sdk/build-tools/*/d8 | tail -1)
  jar cf $OUT/bench.jar -C $K/codec/build/classes/kotlin/jvm/main . -C $K/codec/build/classes/kotlin/jvm/test engineering/carr/strokes/codec/PackBenchmark.class -C $K/core/build/classes/kotlin/jvm/main .
  $D8 --release --min-api 26 --output $OUT/dex.jar $OUT/bench.jar $STD 2>/dev/null
  P=/data/local/tmp/strokepack; adb -s $4 shell mkdir -p $P
  adb -s $4 push $OUT/dex.jar $1 $3 $P/ >/dev/null; adb -s $4 push $2 $P/full.hzb >/dev/null
  A=$(basename $1); C=$(basename $3)
  # compile ahead of time, as an installed release app is
  adb -s $4 shell "cd $P && mkdir -p oat/arm64 && /apex/com.android.art/bin/dex2oat64 --dex-file=$P/dex.jar --oat-file=$P/oat/arm64/dex.odex --instruction-set=arm64 --compiler-filter=speed 2>&1 | tail -2; ls -la oat/arm64 | tail -2"
  one() { adb -s "$SERIAL" shell "CLASSPATH=$P/dex.jar app_process $P $MAIN $1 $2 $TEXT 2>&1"; }
  SERIAL=$4
  run "phone shipped" one old $P/$A
  run "phone full, old" one old $P/full.hzb
  run "phone full, pack" one new $P/$C
  adb -s $4 shell rm -rf $P
fi
