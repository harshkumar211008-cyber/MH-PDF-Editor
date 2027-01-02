package com.mh.pdfeditor;

import java.util.*;

// Snapshots share private image files. Only crop coordinates and editing choices are copied.
final class ScanHistory {
    static final class State {
        final List<Sheet> order;
        final int index;
        final boolean all;
        final float[][] corners;
        final int[] turns,filters;
        State(Studio scan){
            order=new ArrayList<>(scan.pages);index=scan.index;all=scan.all;
            int count=order.size();
            corners=new float[count][];turns=new int[count];filters=new int[count];
            for(int i=0;i<count;i++){
                Sheet sheet=order.get(i);
                corners[i]=sheet.corners.clone();turns[i]=sheet.turns;filters[i]=sheet.filter;
            }
        }
        void restore(Studio scan){
            scan.pages.clear();scan.pages.addAll(order);scan.index=index;scan.all=all;
            scan.layout=false;scan.replace=-1;
            for(int i=0;i<order.size();i++){
                Sheet sheet=order.get(i);
                sheet.corners=corners[i].clone();sheet.turns=turns[i];sheet.filter=filters[i];
            }
        }
    }
    final Deque<State> past=new ArrayDeque<>(),future=new ArrayDeque<>();
    void save(Studio scan){
        Set<Sheet> removed=new HashSet<>();
        for(State state:future)removed.addAll(state.order);
        future.clear();past.push(new State(scan));
        while(past.size()>20)removed.addAll(past.removeLast().order);
        for(State state:past)removed.removeAll(state.order);
        for(Sheet sheet:removed)sheet.dispose();
    }
    void travel(Studio scan,boolean redo){
        Deque<State> from=redo?future:past,to=redo?past:future;
        if(from.isEmpty())return;
        to.push(new State(scan));from.pop().restore(scan);scan.review();
    }
    void close(List<Sheet> current){
        Set<Sheet> files=new HashSet<>(current);
        for(State state:past)files.addAll(state.order);
        for(State state:future)files.addAll(state.order);
        for(Sheet sheet:files)sheet.dispose();
        past.clear();future.clear();
    }
}
