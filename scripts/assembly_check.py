"""Read-only inventory and interference check for the active assembly configuration."""
import argparse
import json
from pathlib import Path
import sys

from batch_support import staged_file
from build_gear import require, wrap
import swlib


def inventory(raw):
    doc = swlib.model(raw)
    assembly = wrap('IAssemblyDoc',raw)
    cfg = doc.ConfigurationManager.ActiveConfiguration.Name
    resolve_result = int(assembly.ResolveAllLightWeightComponents(False))
    components = []
    for item in assembly.GetComponents(False) or ():
        comp = wrap('IComponent2',item)
        virtual = bool(comp.IsVirtual)
        text = comp.GetPathName() or ''
        path = Path(text) if text else None
        exists = bool(path and path.is_absolute() and path.is_file()) if not virtual else None
        suppression = int(comp.GetSuppression2())
        suppressed = suppression == 0
        loaded = not suppressed and comp.GetModelDoc2() is not None and suppression in (2, 3)
        components.append(dict(instance=comp.Name2, configuration=comp.ReferencedConfiguration,
                               virtual=virtual, path=text, file_exists=exists, suppressed=suppressed,
                               suppression_state=suppression,
                               loaded=loaded))
    require(components, '活动配置没有可枚举组件；不能将空结果当作正常')
    components.sort(key=lambda c:c['instance'])
    dependency_values = doc.Extension.GetDependencies(True,True,False,True,False) or ()
    require(len(dependency_values)%2 == 0, '装配依赖返回不是文件名/路径对')
    dependencies = []
    for name,text in zip(dependency_values[::2], dependency_values[1::2]):
        p = Path(text) if text else None
        dependencies.append(dict(name=name,path=text,exists=bool(p and p.is_absolute() and p.is_file())))
    listed = {str(p['path']).casefold() for p in dependencies}
    for comp in components:
        key = comp['path'].casefold()
        if not comp['virtual'] and key and key not in listed:
            dependencies.append(dict(name=Path(comp['path']).name, path=comp['path'],
                                     exists=comp['file_exists']))
            listed.add(key)

    # Rebuild a read-only document in memory so stored mate errors are not the only evidence.
    rebuild = bool(doc.ForceRebuild3(False))
    mates = []
    for kind,name,level in swlib.walk_features(doc):
        if kind!='MateGroup' or level!=0:
            continue
        obj = swlib.find_feature(doc,name).GetFirstSubFeature()
        for _ in range(4000):
            if obj is None:
                break
            feature = wrap('IFeature',obj)
            raw_mate = feature.GetSpecificFeature2()
            if raw_mate is not None:
                mate = wrap('IMate2',raw_mate)
                err = feature.GetErrorCode2(False)
                mates.append(dict(name=feature.Name,type=int(mate.Type),error=int(err[0] if isinstance(err,tuple) else err)))
            obj = feature.GetNextSubFeature()
        else:
            raise RuntimeError('配合枚举超过上限')
    unavailable = [c['instance'] for c in components if not c['suppressed']
                   and (not c['loaded'] or c['file_exists'] is False)]
    interferences = None
    if not unavailable and rebuild:
        mgr = wrap('IInterferenceDetectionMgr',assembly.InterferenceDetectionManager)
        try:
            mgr.TreatCoincidenceAsInterference = False
            mgr.IncludeMultibodyPartInterferences = False
            results = mgr.GetInterferences() or ()
            require(mgr.GetInterferenceCount()==len(results), '干涉数量与读取结果不一致')
            interferences = []
            for item in results:
                hit = wrap('IInterference',item)
                names = [wrap('IComponent2',c).Name2 for c in hit.Components or ()]
                interferences.append(dict(components=names, volume_mm3=hit.Volume*1e9))
        finally:
            mgr.Done()
    return dict(configuration=cfg, rebuilt=rebuild, components=components, dependencies=dependencies,
                mates=mates, interference_skipped_for=unavailable, interferences=interferences,
                lightweight_resolve_code=resolve_result,
                scope='活动配置静态检查；只在内存解析轻化，不测运动/自由度或零件内部多实体干涉')


def run(path,out):
    sw = swlib.app(retries=1)
    previous = sw.GetCurrentWorkingDirectory()
    try:
        with swlib.owned_doc(sw,path) as raw:
            result = inventory(raw)
    finally:
        restore = previous if previous and Path(previous).is_dir() else str(path.parent)
        if not sw.SetCurrentWorkingDirectory(restore):
            print('警告：未能恢复 SolidWorks 工作目录',file=sys.stderr)
    result['sw_revision'] = sw.RevisionNumber()
    with staged_file(out/'assembly-check.json') as result_file:
        result_file.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('model')
    p.add_argument('--out',required=True)
    a=p.parse_args()
    try:
        m,out=Path(a.model).resolve(strict=True),Path(a.out).resolve()
        require(m.is_file() and m.suffix.lower()=='.sldasm', '请选择 SLDASM')
        require(not out.exists(), '输出目录已经存在')
        run(m,out)
    except (ValueError,OSError,RuntimeError) as e:
        p.exit(1,f'装配检查未完成：{e}\n')


if __name__=='__main__':
    sys.exit(main())
